"""Shared filesystems: a parent -> child capability, or a network one.

A shared directory is a **communication channel**. If an instance that is not a
child of the exporter could mount it, two instances the Networks model keeps in
separate communication domains would be able to exchange data over disk: the
isolation `Service.Network` provides only means something if share gating is at
least as strict. Nothing cryptographic enforces that -- only the node can -- so
these rules are a node-conformance property, verifiable and punishable through
reputation.

The invariant, normatively:

* ``shared`` belongs only to the **creator** of the directory: the instance whose
  own image contains it. There is no re-export and no transfer.
* ``guest`` can only ever be exercised by that instance's **direct children**.
* A service that is not a child of the exporter can never attach to the
  directory. **A node that allows it is malicious.**

Sharing is expressed through the ``share`` policy (#670) on directories in
``Container.Filesystem.ItemBranch.policies`` -- an execution-environment concern,
never a ``Service.Network``. The value of the policy holds these keys (see
``src/utils/policies.py`` and ``contract/descriptors/policies/filesystem_entry/share.descriptor``):

* ``role=shared`` — exported to the child instances this instance launches.
* ``role=guest``  — inherited from the parent instance that launched this one.
* ``role=network`` — shared with the members of a network (``network=<position>``, the
  position of the network in ``Service.network``).
* ``access=ro|rw`` — requested access mode for the mount (defaults to ``rw``).
* ``tag=<tag>`` — logical name of the share, used instead of the path.
* ``env=<ENV_VAR>`` — names an environment variable whose *value*
  discriminates which concrete share this is.

``guest`` is an **execution precondition, not an option**: declaring that a
directory is inherited means the service cannot run unless an instance exists
that created that directory and exported it to this one. There is no
"``required``" key because it is always required, and no partial start -- from
inside a guest, a datanode writing to its local disk is indistinguishable from
one whose share came up empty. The launch fails instead, before anything is
spent; see ``src/manager/shares.py``.

The last two keys mirror ``Service.Network``: ``tag`` plays the part of
``Network.tags``, the logical domain. A share is identified by::

    name          = share_tag        if declared, else the exported path
    discriminator = env[share_env]   if share_env is declared, else ""
    share_id      = H(parent_instance_id, name, share_env, discriminator)

The *name of the variable* is part of the identity, not only its value: that is
what makes the match symmetric -- both sides must agree on which variable
discriminates, not just on its value. Without it a child that declares no
``share_env`` would derive the same id as a parent that declares one but was
launched with no value for it, skipping the discriminator altogether.

Naming a share independently of where it is mounted is what lets a child mount
the parent's export wherever suits it, and what keeps the concrete dataset out of
the service specification: one content-addressed service id serves a different
dataset just by being launched with a different value for its ``share_env``
variable, with no repack.

A share is **not durable**, and the tag does not make it so: ``parent_instance_id``
stays in the formula, so a share lives exactly as long as the incarnation of the
parent that created it. If the exporter restarts it gets a new instance id, hence
a new share, and the previous directory is removed with the instance that owned
it. Persistence across restarts is not what this mechanism provides.

**Network shares** (#268) are the second kind, for instances that have no
common parent -- for example six services that a script launches one by one. Here
the scope that replaces the instance tree is a ``Service.Network``, so a share
stays a channel inside a communication domain the Networks model already allows:

* ``role=network`` and ``network=<position>`` — this directory is shared with every instance
  that declares the same network and the same name, variable and value. The network is the
  entry of ``Service.network`` at that position, and the position is not part of the id:
  two services can put the same network at two positions and share the directory.

A network share is **symmetric**: it has no owner and no ``shared``/``guest``
sides. The first member that materializes it seeds it with its own packaged
subtree, and it is removed when its last member stops. Its id::

    share_id = H("network", domain_formal, domain_value, name, share_env, discriminator)

``domain_formal`` is the text of the formal of ``Service.Network.domain`` and
``domain_value`` its value after ``${VAR}`` substitution. Two domains with the same
formal and the same value are one network, so they give one id, whatever their tags
or their positions are. A side that declares a value and a side that declares none
are two shares.

This id is a local key of the node: it names the directory and the virtio-fs tag of
the share on the host, and it never goes on the wire. To ask a peer for a share, the
node sends the share itself (:class:`NetworkShare`, ``ShareLocationRequest``), and the
peer compares it by structure (:func:`same_share`).

VirtioFS is one runtime implementation of the materialization (see
``src/virtualizers/microvm/shares.py``); the service specification stays
completely independent of it.

This module is intentionally free of DB / RPC / virtualizer dependencies so the
model stays pure and unit-testable. Everything here is decidable from a spec
alone, which is what makes it validatable at pack time; whether an exporter
actually exists is not, and lives in ``src/manager/shares.py``.
"""
from __future__ import annotations

import hashlib
import posixpath
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Mapping, Optional, Sequence

from protos import celaut_pb2 as celaut
from src.identity.node_identity import same_declaration
from src.manager.network_templates import Missing, has_placeholders, substitute
from src.utils import config_file, descriptor_file, formal_parts, network_domain
from src.utils.container_filesystem import FilesystemNotStored, load_container_filesystem
from src.utils import policies

# First field of the material a share id is hashed from. It keeps the two kinds
# of share in separate id spaces whatever text the other fields carry.
_PARENT_DOMAIN = "parent"
_NETWORK_DOMAIN = "network"

ACCESS_RO = policies.ACCESS_RO
ACCESS_RW = policies.ACCESS_RW


@dataclass(frozen=True)
class SharedDir:
    """A directory a service exports to its children, imports from its parent,
    or shares with the members of a network."""
    path: str        # absolute guest path of the directory (e.g. /mnt/photos)
    shared: bool     # exported to children (shared=true)
    guest: bool      # inherited from parent (guest=true)
    access: str      # "ro" | "rw"
    tag: str = ""    # share_tag: logical name of the share, "" => use the path
    env: str = ""    # share_env: env var discriminating the concrete share
    network: Optional[int] = None  # position in Service.network of the network that scopes the share

    @property
    def readonly(self) -> bool:
        return self.access == ACCESS_RO

    @property
    def share_name(self) -> str:
        """The share's logical name: its tag when it declares one, else the path
        it is mounted at."""
        return self.tag or self.path


@dataclass(frozen=True)
class ShareRef:
    """One side of a share: its id, plus the parts that name it in the clear.

    The id alone cannot explain a refusal -- it is a hash, so all it can say is
    that X is not in {Y, Z}. Two failures with opposite diagnoses collapse into
    that same non-membership: the parent not exporting this name at all is a
    *composition* error (incompatible services, or launched from the wrong
    parent), while exporting it under a different discriminator is a
    *configuration* error (a typo in the variable, or one left undefined). So the
    name, the variable and its value travel alongside the id.
    """
    share_id: str
    name: str            # share_tag, or the mount path when none is declared
    env: str             # name of the share_env variable, "" if none
    discriminator: str   # value of that variable, "" if none or unset
    path: str            # where this side mounts it
    readonly: bool       # how this side mounts it
    network: Optional[int] = None  # position of the scoping network, None for a parent share
    # The digest of a network share under each algorithm that this node knows, by type
    # (``network_share_ids``). ``share_id`` is the one of SHA-256. Empty for a parent share.
    ids: Mapping[str, str] = field(default_factory=dict, compare=False, hash=False)
    # What a network share is, as a peer is asked for it. None for a parent share.
    network_share: Optional["NetworkShare"] = field(default=None, compare=False, hash=False)

    def describe(self) -> str:
        env_part = f", {self.env}={self.discriminator or '<unset>'}" if self.env else ""
        network_part = f" in network {self.network}" if self.network is not None else ""
        return f"'{self.name}'{env_part}{network_part}"


def declaration_from_policies(
    path: str,
    entry_policies,
) -> "SharedDir | None":
    """Build a :class:`SharedDir` for ``path`` if its policies declare a share.

    Returns ``None`` when the directory has no ``share`` policy. Raises ``ValueError``
    (a :class:`~src.utils.policies.PolicyError`) on a policy that this node does not
    accept: an unknown one, a repeated one, or a ``share`` value that is not valid.
    """
    parsed = policies.check_list(
        entry_policies, policies.PLACE_ENTRY_DIRECTORY, f"directory '{path}'"
    )
    value = parsed.get(policies.SHARE)
    if value is None:
        return None
    role = value["role"]
    # The path of a share is the one thing here a *remote* spec gets to point at
    # something outside itself: the node reads the exporter's subtree off the
    # image to seed the share with it. A protobuf carries whatever the sending
    # peer put in it, `..` included, so a declared path that is not already its
    # own normal form is refused rather than resolved.
    if path != posixpath.normpath(path):
        raise ValueError(
            f"share path '{path}' is not normalized; a shared/guest directory "
            f"cannot be named through '.', '..' or an empty component"
        )
    return SharedDir(
        path=path,
        shared=role == policies.ROLE_SHARED,
        guest=role == policies.ROLE_GUEST,
        access=value.get("access", ACCESS_RW),
        tag=value.get("tag", ""),
        env=value.get("env", ""),
        network=int(value["network"]) if "network" in value else None,
    )


def _join(parent: str, name: str) -> str:
    if not parent.endswith("/"):
        parent += "/"
    return parent + name


def _walk(
    fs: celaut.Service.Container.Filesystem,
    parent_path: str,
    enclosing: Optional[SharedDir],
) -> List[SharedDir]:
    out: List[SharedDir] = []
    for branch in fs.branch:
        path = _join(parent_path, branch.name)
        is_dir = branch.HasField("filesystem")
        if is_dir:
            decl = declaration_from_policies(path, branch.policies)
        else:
            # A file, a link or a device: no setting is valid on it.
            policies.check_list(branch.policies, policies.PLACE_ENTRY_FILE, f"entry '{path}'")
            decl = None
        if is_dir and branch.filesystem.policies:
            # A nested filesystem is not separately mounted: nothing there could be honoured.
            policies.check_list(
                branch.filesystem.policies, policies.PLACE_NESTED, f"the subdirectory '{path}'"
            )
        if decl is not None and enclosing is not None:
            # Nesting is how a re-export would be smuggled in: a `shared` inside
            # a `guest` subtree hands a grandchild the grandparent's share, which
            # the invariant forbids outright. Two overlapping declarations are
            # also two mounts covering one path, with the winner decided by the
            # order of the mount plan -- undefined, not a policy.
            raise ValueError(
                f"share declaration on '{path}' is nested inside the one on "
                f"'{enclosing.path}'; a shared/guest/network directory cannot contain "
                f"another, and an inherited directory can never be re-exported"
            )
        if decl is not None:
            out.append(decl)
        if is_dir:
            out.extend(_walk(branch.filesystem, path, decl or enclosing))
    return out


def _reject_duplicate_names(declarations: List[SharedDir]) -> None:
    """One name per side: two directories cannot resolve to a single share.

    A filesystem tree cannot hold one path twice, so path-named shares never
    collide; a ``share_tag`` can be repeated. Two exports sharing a name resolve
    to one share id, hence one virtio-fs tag emitted as two devices and two mount
    points onto one host directory. Network shares are one side per network.
    """
    networks = sorted({d.network for d in declarations if d.network is not None})
    for side, group in (
        ("shared", [d for d in declarations if d.shared]),
        ("guest", [d for d in declarations if d.guest]),
        *(
            (f"shared in network {n}", [d for d in declarations if d.network == n])
            for n in networks
        ),
    ):
        seen: Dict[str, str] = {}
        for d in group:
            clash = seen.get(d.share_name)
            if clash is not None:
                raise ValueError(
                    f"'{clash}' and '{d.path}' are both {side} under the name "
                    f"'{d.share_name}'; give them different tags"
                )
            seen[d.share_name] = d.path


def declarations_for_filesystem(
    filesystem: celaut.Service.Container.Filesystem,
) -> List[SharedDir]:
    """All shared/guest declarations in a container filesystem tree.

    Takes the tree itself rather than the service holding it, for the one caller
    that has the tree and not yet the service: the packer builds
    ``Container.Filesystem`` in memory and has to judge it *before* storing it as
    a block, which is what ``load_container_filesystem`` would have to read back.
    Same walk and same rules either way, so a declaration the packer refuses is
    exactly one a node would have refused later.

    Raises ``ValueError`` on anything a spec alone can be judged on: a policy that this node
    does not accept, a share on a non-directory, a nested declaration, or two of them resolving to one
    share.
    """
    policies.check_list(filesystem.policies, policies.PLACE_ROOT, "the root filesystem")
    declarations = _walk(filesystem, "/", None)
    _reject_duplicate_names(declarations)
    return declarations


def declarations_for_service(service: celaut.Service) -> List[SharedDir]:
    """All shared/guest directory declarations in a service's container fs.

    Raises ``ValueError`` on anything a spec alone can be judged on: a policy that this node
    does not accept, a share on a non-directory, a nested declaration, two of them resolving to one
    share, or a ``network`` that is not a position of ``Service.network``.
    """
    # Before the tree is read: a service that this node does not understand is
    # refused whether or not it holds the tree.
    policies.check_list(service.container.init.policies, policies.PLACE_INIT, "init")
    policies.check_service_slots(service)
    try:
        filesystem = load_container_filesystem(service)
    except FilesystemNotStored:
        # A partial service: this node cannot read the tree, so it cannot judge the
        # declarations. The node that runs the service reads its own copy and judges them.
        return []
    declarations = declarations_for_filesystem(filesystem)
    _reject_undeclared_networks(service, declarations)
    _reject_one_network_twice(service, declarations)
    config_file.reject_entry(config_file.path_of(service), filesystem)
    return declarations


def exported_dirs(service: celaut.Service) -> List[SharedDir]:
    """Directories this service exports to its children (shared=true)."""
    return [d for d in declarations_for_service(service) if d.shared]


def guest_dirs(service: celaut.Service) -> List[SharedDir]:
    """Directories this service inherits from its parent (guest=true)."""
    return [d for d in declarations_for_service(service) if d.guest]


def network_dirs(service: celaut.Service) -> List[SharedDir]:
    """Directories this service shares with the members of a network
    (``network=<position>``)."""
    return [d for d in declarations_for_service(service) if d.network is not None]


def service_requires_parent_colocation(service: celaut.Service) -> bool:
    """True if the service imports any directory from its parent and therefore
    must be scheduled on the same node as that parent."""
    return bool(guest_dirs(service))


def declared_network(
    service: celaut.Service, position: int
) -> Optional[celaut.Service.Network]:
    """The entry of ``Service.network`` at ``position``, or None if there is none.

    A share names its network by that position (``policies/filesystem_entry/share``).
    """
    if isinstance(position, bool) or not isinstance(position, int):
        return None
    if 0 <= position < len(service.network):
        return service.network[position]
    return None


def _reject_undeclared_networks(
    service: celaut.Service, declarations: List[SharedDir]
) -> None:
    """Refuse a ``network`` that is not the position of a network of the service.

    A network share is a channel inside a communication domain. A service that
    does not declare the domain asks for no peers there, so the share would be the
    only channel into it: that is the isolation ``Service.Network`` gives, broken
    over disk. Decidable from the spec alone, so the packer refuses it too.
    """
    for d in declarations:
        if d.network is not None and declared_network(service, d.network) is None:
            raise ValueError(
                f"directory '{d.path}' is shared in network {d.network}, but "
                f"Service.network has {len(service.network)} network(s) and no "
                f"network at that position"
            )


def _reject_one_network_twice(
    service: celaut.Service, declarations: List[SharedDir]
) -> None:
    """Refuse two directories that name one domain and one share name.

    The position is not part of the id of a share, so two positions that hold the
    same domain are one network, and the same name in both is one share twice (the
    check of ``_reject_duplicate_names``, across positions).
    """
    bibliography = descriptor_file.bibliography_of(service)
    seen: List[tuple] = []
    for d in declarations:
        if d.network is None:
            continue
        network = declared_network(service, d.network)
        for other, other_network, other_path in seen:
            if (other == d.share_name
                    and network_domain.same_domain(network, other_network, bibliography, bibliography)):
                raise ValueError(
                    f"'{other_path}' and '{d.path}' are both shared under the name "
                    f"'{d.share_name}' in networks with the same domain; give them "
                    f"different tags"
                )
        seen.append((d.share_name, network, d.path))


def share_discriminator(
    declaration: SharedDir,
    env_values: Optional[Mapping[str, bytes]] = None,
) -> str:
    """Value that tells apart two shares of the same logical name.

    Empty when the declaration names no ``share_env``, and equally empty when it
    names one the instance was launched without: two instances missing the same
    variable are in the same (unnamed) domain, exactly as two that set it to the
    same value are. That does not weaken the match, because the *name* of the
    variable is hashed too: only a side declaring the same ``share_env`` can
    reach the same share at all.
    """
    if not declaration.env:
        return ""
    raw = (env_values or {}).get(declaration.env)
    if raw is None:
        return ""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    return bytes(raw).decode("utf-8", "replace")


def _hash_fields(*fields: bytes, algorithm: Callable = hashlib.sha256) -> str:
    """sha256 of the fields, each prefixed by its length.

    Length-prefixing rather than a separator: several fields carry text the spec
    or the launcher chose, so with a separator ``name="a\\0b"`` and ``name="a",
    discriminator="b"`` would hash alike and a service could reach a share it was
    never granted by putting the separator in its own tag. Length-prefixing makes
    the encoding injective, so no validation has to stand in for it.
    """
    material = b"".join(len(part).to_bytes(4, "big") + part for part in fields)
    return algorithm(material).hexdigest()


def share_id(
    parent_instance_id: str, name: str, env: str = "", discriminator: str = ""
) -> str:
    """Stable content id of a parent -> child shared directory.

    ``name`` is the declaration's ``share_tag`` or, absent one, the exported
    path; ``env`` is the name of its ``share_env`` variable and ``discriminator``
    that variable's value. Both sides of a share derive the id from the *same*
    parent instance id -- the exporter's own, the importer's ``father_id`` -- so a
    child can never address a share belonging to a different parent, whatever it
    names it.
    """
    if not parent_instance_id:
        raise ValueError("parent_instance_id is required to identify a share")
    return _hash_fields(
        _PARENT_DOMAIN.encode("utf-8"),
        parent_instance_id.encode("utf-8"),
        name.encode("utf-8"),
        env.encode("utf-8"),
        discriminator.encode("utf-8"),
    )


# The hash algorithms that this node knows, by type: the digest of the empty input (rule 3.9
# of the contract). They are the ones that the node uses for ids: blake2b-256 (descriptors,
# ledger, receipts), SHA-256 (the id of a network share) and SHA3-256 (the id of a service).
HASHES: Dict[str, Callable] = {
    algorithm(b"").hexdigest(): algorithm
    for algorithm in (
        lambda data: hashlib.blake2b(data, digest_size=32),
        hashlib.sha256,
        hashlib.sha3_256,
    )
}
# The type of the id that the node writes (``share_id.network`` of the formal of ``share``):
# SHA-256, the digest of the empty input with the hash of the concept of the algorithm.
SHARE_ID_TYPE = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
assert SHARE_ID_TYPE in HASHES
# An id on the wire, whatever its algorithm: lowercase base 16 for the type and the digest. A
# node that does not know the type cannot hold the share, but it can read that the id is one.
_WIRE_ID = re.compile(r"([0-9a-f]{1,256}):([0-9a-f]{1,256})")


def share_wire_id(digest: str) -> str:
    """``<type>:<digest>``, the id of a network share in ``ShareLocationRequest``. The
    digest is the one of SHA-256, which the formal of ``share`` gives."""
    return f"{SHARE_ID_TYPE}:{digest}"


def digest_of_wire_id(share_id: str) -> Optional[str]:
    """The digest of an id ``<type>:<digest>`` of SHA-256 in lowercase base 16, or None if the
    text is not one."""
    parsed = split_wire_id(share_id)
    return parsed[1] if parsed and parsed[0] == SHARE_ID_TYPE else None


def split_wire_id(share_id: str) -> Optional[tuple]:
    """``(type, digest)`` of an id of an algorithm that this node knows, with the digest of
    the length of that algorithm, or None."""
    found = _WIRE_ID.fullmatch(share_id or "")
    if not found:
        return None
    kind, digest = found.groups()
    algorithm = HASHES.get(kind)
    if algorithm is None or len(digest) != len(algorithm(b"").hexdigest()):
        return None
    return kind, digest


def held_by_wire_id(share_id: str, holds: Callable[[str, str], bool]) -> bool:
    """Whether this node holds the network share that ``share_id`` (``<type>:<digest>``) names.

    ``holds`` takes a type and a digest of an algorithm that the node knows (``HASHES``), and
    says whether the node holds that share. An id of an algorithm that this node does not
    know is a share that it cannot hold: the answer is False. Raises ``ValueError`` for a
    text that is not ``<type>:<digest>`` in lowercase base 16.
    """
    if not _WIRE_ID.fullmatch(share_id or ""):
        raise ValueError("the id of a network share is <type>:<digest> in lowercase base 16")
    parsed = split_wire_id(share_id)
    return False if parsed is None else bool(holds(*parsed))


def network_share_id(
    domain_formal: bytes,
    domain_value: bytes,
    name: str,
    env: str = "",
    discriminator: bytes = b"",
    algorithm: Callable = hashlib.sha256,
) -> str:
    """The local key of a network shared directory (#268): see :class:`NetworkShare`.

    SHA-256 (``algorithm``) over these fields in order, each as its length in 4 bytes big-endian and then
    its bytes: the text ``network``; the bytes of the formal of ``Service.Network.domain``;
    the value of the domain, after ``${VAR}`` is replaced; the name of the share (its tag,
    or its path); the name of its ``env`` variable, or no bytes; the bytes of the value of
    that variable, or no bytes. The position of the network is not a field. Every member that
    declares the same domain, name, variable and value derives this key on this node,
    whichever parent it runs under.
    """
    return _hash_fields(
        _NETWORK_DOMAIN.encode("utf-8"),
        bytes(domain_formal),
        bytes(domain_value),
        name.encode("utf-8"),
        env.encode("utf-8"),
        bytes(discriminator),
        algorithm=algorithm,
    )


def network_share_ids(
    domain_formal: bytes,
    domain_value: bytes,
    name: str,
    env: str = "",
    discriminator: bytes = b"",
) -> Dict[str, str]:
    """The digest of a network share under each algorithm of ``HASHES``, by type. The fields
    are the ones of :func:`network_share_id`; only the hash changes."""
    return {
        kind: network_share_id(domain_formal, domain_value, name, env, discriminator, algorithm)
        for kind, algorithm in HASHES.items()
    }


@dataclass(frozen=True, eq=False)
class NetworkShare:
    """A network share: the domain that scopes it, its name, and the variable that divides
    it with the value of that variable. Compare two with :func:`same_share`.

    ``domain`` has the value after the settings of the network. ``bibliography`` is the one
    of the artifact that holds the domain (``None``: catalog form, as in
    ``descriptor_file.equal``).
    """
    domain: celaut.Policy
    bibliography: Optional[Sequence[celaut.Descriptor]]
    name: str
    env: str = ""
    env_value: bytes = b""

    def key_fields(self) -> tuple:
        """The fields of :func:`network_share_id` for this share."""
        return (descriptor_file.formal_text(self.domain.descriptor, self.bibliography),
                self.domain.value, self.name, self.env, self.env_value)

    def local_key(self) -> str:
        """The key of this node for the share. Equal shares give equal keys. Different
        shares can give one key (a text that spells the id of a reference), so a key finds a
        candidate and :func:`same_share` decides."""
        return network_share_id(*self.key_fields())

    def to_request(self) -> celaut.ShareLocationRequest:
        """The request of ``LocateShare``. Its bibliography has only the entries that the
        domain names, and the references are the indexes of that list."""
        request = celaut.ShareLocationRequest(
            domain=self.domain, name=self.name, env=self.env, env_value=self.env_value)
        extras: List[celaut.Descriptor] = []
        if self.bibliography is not None:
            # ``message_bibliography`` takes catalog form: the entries of this bibliography
            # are extras, which are after the files of the contract.
            first = len(descriptor_file.files())
            extras = [_shifted(entry, first) for entry in self.bibliography]
            request.domain.descriptor.CopyFrom(_shifted(request.domain.descriptor, first))
        request.bibliography.extend(
            descriptor_file.message_bibliography([request.domain], extras=extras))
        return request

    @classmethod
    def from_request(cls, request: celaut.ShareLocationRequest) -> "NetworkShare":
        """The share of a request that came from outside this process. Raises ``ValueError``
        for a request that does not describe a complete share."""
        if not request.HasField("domain") or not request.domain.descriptor.formal:
            raise ValueError("the request has no domain with a formal")
        bibliography = list(request.bibliography)
        formal_parts.validate([request.domain.descriptor], bibliography)
        if has_placeholders(request.domain.value):
            raise ValueError("the value of the domain still has a ${VAR}: the share is not complete")
        return cls(domain=request.domain, bibliography=bibliography, name=request.name,
                   env=request.env, env_value=request.env_value)


def _shifted(descriptor: celaut.Descriptor, offset: int) -> celaut.Descriptor:
    """A copy of ``descriptor`` with ``offset`` added to each reference."""
    out = celaut.Descriptor()
    out.CopyFrom(descriptor)
    for part in out.formal:
        if part.WhichOneof("part") == "ref":
            part.ref += offset
    return out


def same_share(a: NetworkShare, b: NetworkShare) -> bool:
    """True if ``a`` and ``b`` are one network share: the formals of the domains are not
    empty and equal by structure, and the value, the name, the variable and the value of
    the variable have the same bytes. Tags and prose do not count."""
    return (same_declaration(a.domain.descriptor, b.domain.descriptor,
                             a.bibliography, b.bibliography)
            and a.domain.value == b.domain.value
            and a.name == b.name
            and a.env == b.env
            and a.env_value == b.env_value)


def share_ref(
    parent_instance_id: str,
    declaration: SharedDir,
    env_values: Optional[Mapping[str, bytes]] = None,
) -> ShareRef:
    """Resolve one declaration into a :class:`ShareRef`, as seen by an instance
    whose environment is ``env_values``."""
    discriminator = share_discriminator(declaration, env_values)
    return ShareRef(
        share_id=share_id(
            parent_instance_id, declaration.share_name, declaration.env, discriminator
        ),
        name=declaration.share_name,
        env=declaration.env,
        discriminator=discriminator,
        path=declaration.path,
        readonly=declaration.readonly,
    )


class UnresolvedNetworkShare(ValueError):
    """A network share whose network ``formal`` still has an unanswered ``${VAR}``.

    The share's identity is not complete until the launcher answers it, and a
    guess would put the instance into a share of a different domain.
    """


def _discriminator_bytes(
    declaration: SharedDir, env_values: Optional[Mapping[str, bytes]]
) -> bytes:
    """The bytes of the value of the ``env`` variable of the share, or no bytes."""
    if not declaration.env:
        return b""
    raw = (env_values or {}).get(declaration.env)
    if raw is None:
        return b""
    return raw.encode("utf-8") if isinstance(raw, str) else bytes(raw)


def network_share_ref(
    service: celaut.Service,
    declaration: SharedDir,
    env_values: Optional[Mapping[str, bytes]] = None,
) -> ShareRef:
    """Resolve one ``network`` declaration into a :class:`ShareRef`.

    Raises ``ValueError`` when the service has no network at the position, and
    :class:`UnresolvedNetworkShare` when the value of its domain cannot be completed
    from ``env_values``.
    """
    network = declared_network(service, declaration.network)
    if network is None:
        raise ValueError(
            f"directory '{declaration.path}' is shared in network "
            f"{declaration.network}, but Service.network has no network at that position"
        )
    value = substitute(bytes(network.domain.value), dict(env_values or {}))
    if isinstance(value, Missing):
        problems = [f"unset: {', '.join(value.variables)}"] if value.variables else []
        problems.extend(value.malformed)
        raise UnresolvedNetworkShare(
            f"directory '{declaration.path}' is shared in network "
            f"{declaration.network}, whose domain value is not complete "
            f"({'; '.join(problems)}). The share's identity includes the "
            f"domain, so the instance cannot be placed in it."
        )
    share = NetworkShare(
        domain=celaut.Policy(descriptor=network.domain.descriptor, value=value),
        bibliography=descriptor_file.bibliography_of(service),
        name=declaration.share_name,
        env=declaration.env,
        env_value=_discriminator_bytes(declaration, env_values),
    )
    fields = share.key_fields()
    return ShareRef(
        share_id=network_share_id(*fields),
        ids=network_share_ids(*fields),
        network_share=share,
        name=declaration.share_name,
        env=declaration.env,
        discriminator=share_discriminator(declaration, env_values),
        path=declaration.path,
        readonly=declaration.readonly,
        network=declaration.network,
    )


def exported_refs(
    service: celaut.Service,
    instance_id: str,
    env_values: Optional[Mapping[str, bytes]] = None,
) -> List[ShareRef]:
    """The shares this instance exports to the children it launches."""
    return [share_ref(instance_id, d, env_values) for d in exported_dirs(service)]


def guest_refs(
    service: celaut.Service,
    father_id: str,
    env_values: Optional[Mapping[str, bytes]] = None,
) -> List[ShareRef]:
    """The shares this instance inherits from the parent that launched it."""
    if not father_id:
        return []
    return [share_ref(father_id, d, env_values) for d in guest_dirs(service)]


def network_refs(
    service: celaut.Service,
    env_values: Optional[Mapping[str, bytes]] = None,
) -> List[ShareRef]:
    """The network shares this instance takes part in."""
    return [network_share_ref(service, d, env_values) for d in network_dirs(service)]
