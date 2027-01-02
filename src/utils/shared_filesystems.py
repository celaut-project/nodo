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
* ``size=<bytes>`` — the size of the share. Mandatory with ``role=shared``, optional with
  ``role=network``. The share is part of ``at_init.disk_space`` of its exporter, or of
  each member of a network share (#970). A member that declares no size joins the share
  that exists, of any size.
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
``Network.domain``, the logical domain. A share is identified by::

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

    share_id = H("network", domain_formal, domain_value, name, share_env, discriminator, size)

``domain_formal`` is the text of the formal of ``Service.Network.domain`` and
``domain_value`` its value after ``${VAR}`` substitution. Two domains with the same
formal and the same value are one network, so they give one id, whatever their
positions are. A side that declares a value and a side that declares none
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
from typing import Dict, List, Mapping, Optional, Sequence

from protos import celaut_pb2 as celaut
from src.utils import env_record
from src.identity.node_identity import same_declaration
from src.manager.network_templates import Missing, has_placeholders, substitute
from src.utils import config_file, descriptor_file, formal_parts, network_domain, quantities
from src.utils.container_filesystem import FilesystemNotStored, load_container_filesystem
from src.utils import policies, service_lists
from src.utils.formal_parts import parts_of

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
    size: int = 0    # bytes of the share; 0 => not declared (a guest, or a network member)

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
    size: int = 0        # bytes of the share; 0 for a guest, and for a member that declares none
    # What a network share is, as a peer is asked for it. None for a parent share.
    network_share: Optional["NetworkShare"] = field(default=None, compare=False, hash=False)

    def describe(self) -> str:
        value = self.discriminator or "<unset>"
        # Not the value of a secret name, nor what the node recorded for it.
        if self.discriminator and env_record.is_secret(self.env):
            value = "<secret>"
        env_part = f", {self.env}={value}" if self.env else ""
        network_part = f" in network {self.network}" if self.network is not None else ""
        return f"'{self.name}'{env_part}{network_part}"


def declaration_from_policies(
    path: str,
    entry_policies,
    bibliography,
) -> "SharedDir | None":
    """Build a :class:`SharedDir` for ``path`` if its policies declare a share.
    ``bibliography`` is as in :func:`declarations_for_filesystem`.

    Returns ``None`` when the directory has no ``share`` policy. Raises ``ValueError``
    (a :class:`~src.utils.policies.PolicyError`) on a policy that this node does not
    accept: an unknown one, a repeated one, or a ``share`` value that is not valid.
    """
    parsed = policies.check_list(
        entry_policies, policies.PLACE_ENTRY_DIRECTORY, f"directory '{path}'", bibliography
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
        size=int(value.get("size", 0)),
    )


def _join(parent: str, name: str) -> str:
    if not parent.endswith("/"):
        parent += "/"
    return parent + name


def _walk(
    fs: celaut.Service.Container.Filesystem,
    parent_path: str,
    enclosing: Optional[SharedDir],
    bibliography,
) -> List[SharedDir]:
    out: List[SharedDir] = []
    for branch in fs.branch:
        path = _join(parent_path, branch.name)
        is_dir = branch.HasField("filesystem")
        if is_dir:
            decl = declaration_from_policies(path, branch.policies, bibliography)
        else:
            # A file, a link or a device: no setting is valid on it.
            policies.check_list(
                branch.policies, policies.PLACE_ENTRY_FILE, f"entry '{path}'", bibliography)
            decl = None
        if is_dir and branch.filesystem.policies:
            # A nested filesystem is not separately mounted: nothing there could be honoured.
            policies.check_list(
                branch.filesystem.policies, policies.PLACE_NESTED, f"the subdirectory '{path}'",
                bibliography,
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
            out.extend(_walk(branch.filesystem, path, decl or enclosing, bibliography))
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
    bibliography,
) -> List[SharedDir]:
    """All shared/guest declarations in a container filesystem tree.

    Takes the tree itself rather than the service holding it, for the one caller
    that has the tree and not yet the service: the packer builds
    ``Container.Filesystem`` in memory and has to judge it *before* storing it as
    a block, which is what ``load_container_filesystem`` would have to read back.
    Same walk and same rules either way, so a declaration the packer refuses is
    exactly one a node would have refused later.

    The references of the formals are indexes of ``bibliography``: the one of the Service
    that holds the tree. ``None`` is catalog form, for the tree that the packer has not
    stored yet. It has no default.

    Raises ``ValueError`` on anything a spec alone can be judged on: a policy that this node
    does not accept, a share on a non-directory, a nested declaration, or two of them resolving to one
    share.
    """
    policies.check_list(
        filesystem.policies, policies.PLACE_ROOT, "the root filesystem", bibliography)
    declarations = _walk(filesystem, "/", None, bibliography)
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
    bibliography = descriptor_file.bibliography_of(service)
    policies.check_list(
        service.container.init.policies, policies.PLACE_INIT, "init", bibliography)
    policies.check_service_slots(service)
    service_lists.check_ports(service.api.slot)
    try:
        filesystem = load_container_filesystem(service)
    except FilesystemNotStored:
        # A partial service: this node cannot read the tree, so it cannot judge the
        # declarations. The node that runs the service reads its own copy and judges them.
        return []
    service_lists.check_names(filesystem)
    # A stored tree is never in catalog form: with no entry, a reference is an error.
    declarations = declarations_for_filesystem(filesystem, service.bibliography)
    _reject_undeclared_networks(service, declarations)
    _reject_one_network_twice(service, declarations)
    config_file.reject_entry(config_file.path_of_policies(
        service.container.init.policies, bibliography), filesystem)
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


def _hash_fields(*fields: bytes) -> str:
    """sha256 of the fields, each prefixed by its length.

    Length-prefixing rather than a separator: several fields carry text the spec
    or the launcher chose, so with a separator ``name="a\\0b"`` and ``name="a",
    discriminator="b"`` would hash alike and a service could reach a share it was
    never granted by putting the separator in its own tag. Length-prefixing makes
    the encoding injective, so no validation has to stand in for it.
    """
    material = b"".join(len(part).to_bytes(4, "big") + part for part in fields)
    return hashlib.sha256(material).hexdigest()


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


def network_share_id(
    domain_hash: bytes,
    domain_value: bytes,
    name: str,
    env: str = "",
    discriminator: bytes = b"",
    size: int = 0,
) -> str:
    """The local key of a network shared directory (#268): see :class:`NetworkShare`.

    SHA-256 over these fields in order, each as its length in 4 bytes big-endian and then
    its bytes: the text ``network``; the local hash of ``Service.Network.domain`` in
    hexadecimal (``formal_parts.local_hash``);
    the value of the domain, after ``${VAR}`` is replaced; the name of the share (its tag,
    or its path); the name of its ``env`` variable, or no bytes; the bytes of the value of
    that variable, or no bytes; the size in base 10, or no bytes for a share with none. The
    position of the network is not a field. Every member that
    declares the same domain, name, variable, value and size derives this key on this node,
    whichever parent it runs under.
    """
    return _hash_fields(
        _NETWORK_DOMAIN.encode("utf-8"),
        bytes(domain_hash),
        bytes(domain_value),
        name.encode("utf-8"),
        env.encode("utf-8"),
        bytes(discriminator),
        str(size).encode() if size else b"",
    )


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
    size: int = 0    # 0: the member declares none

    def key_fields(self) -> tuple:
        """The fields of :func:`network_share_id` for this share."""
        return (descriptor_file.local_hash(self.domain.descriptor, self.bibliography).encode(),
                self.domain.value, self.name, self.env, self.env_value, self.size)

    def local_key(self) -> str:
        """The key of this node for the share. Equal shares give equal keys. The key finds
        a candidate, and :func:`same_share` decides."""
        return network_share_id(*self.key_fields())

    def to_request(self):
        """The request of ``LocateShare``. Its bibliography has only the entries that the
        domain names, and the references are the indexes of that list. The result is a
        ``ShareLocationRequest``, or its ``descriptor_blocks.BlockedMessage``."""
        request = celaut.ShareLocationRequest(
            domain=self.domain, name=self.name, env=self.env, env_value=self.env_value)
        if self.size:
            request.size = self.size
        extras: List[celaut.Descriptor] = []
        if self.bibliography is not None:
            # ``message_bibliography`` takes catalog form: the entries of this bibliography
            # are extras, which are after the files of the contract.
            first = len(descriptor_file.files())
            # Only the entries that the domain names, at any depth: the others are not in
            # the request, and their texts can be in blocks (``utils.ServiceOutline``).
            named, pending = set(), [self.domain.descriptor]
            while pending:
                for kind, value in map(formal_parts.unpack, parts_of(pending.pop())):
                    if kind == formal_parts.REF and value not in named and value < len(self.bibliography):
                        named.add(value)
                        pending.append(self.bibliography[value])
            extras = [_shifted(entry, first) if i in named else celaut.Descriptor()
                      for i, entry in enumerate(self.bibliography)]
            for part in parts_of(request.domain.descriptor):
                if part.WhichOneof("part") == formal_parts.REF:
                    part.ref += first
        # Imported here: this module has no bee-rpc.
        from src.utils import descriptor_blocks
        return descriptor_blocks.add_bibliography(request, extras)

    @classmethod
    def from_request(cls, request: celaut.ShareLocationRequest) -> "NetworkShare":
        """The share of a request that came from outside this process. Raises ``ValueError``
        for a request that does not describe a complete share."""
        if not request.HasField("domain") or not parts_of(request.domain.descriptor):
            raise ValueError("the request has no domain with a formal")
        bibliography = list(request.bibliography)
        formal_parts.validate([request.domain.descriptor], bibliography)
        if has_placeholders(request.domain.value):
            raise ValueError("the value of the domain still has a ${VAR}: the share is not complete")
        return cls(domain=request.domain, bibliography=bibliography, name=request.name,
                   env=request.env, env_value=request.env_value, size=request.size)


def _shifted(descriptor, offset: int):
    """``descriptor_file.extra_entry`` of ``descriptor`` with ``offset`` added to each
    reference. A text that is in a block stays there."""
    return descriptor_file.extra_entry(descriptor, lambda ref: ref + offset)


def same_share(a: NetworkShare, b: NetworkShare) -> bool:
    """True if ``a`` and ``b`` are one network share: the formals of the domains are not
    empty and equal by structure, the value, the name, the variable and the value of
    the variable have the same bytes, and the sizes are equal or one of the two has none."""
    return ((not a.size or not b.size or a.size == b.size)
            and same_declaration(a.domain.descriptor, b.domain.descriptor,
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
        size=declaration.size,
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
    bibliography = descriptor_file.bibliography_of(service)
    value = bytes(network.domain.value)
    # Only a network with a template has variables. In all others ``${NAME}`` is text.
    if network_domain.template_keys(network, bibliography):
        value = substitute(value, dict(env_values or {}))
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
        bibliography=bibliography,
        name=declaration.share_name,
        env=declaration.env,
        env_value=_discriminator_bytes(declaration, env_values),
        size=declaration.size,
    )
    return ShareRef(
        share_id=share.local_key(),
        network_share=share,
        name=declaration.share_name,
        env=declaration.env,
        discriminator=share_discriminator(declaration, env_values),
        path=declaration.path,
        readonly=declaration.readonly,
        network=declaration.network,
        size=declaration.size,
    )


def counts_in_disk(declaration: SharedDir) -> bool:
    """Whether the share is a part of the disk of the instance that declares it: one that
    it exports, or a network share. A share that it inherits is the disk of its exporter."""
    return declaration.shared or declaration.network is not None


def declared_share_bytes(declarations: Sequence[SharedDir]) -> int:
    """The bytes that the declared sizes take from ``at_init.disk_space``."""
    return sum(d.size for d in declarations if counts_in_disk(d))


def require_room_for_the_image(declarations: Sequence[SharedDir], disk_at_init: int) -> None:
    """Refuse shares that leave no space of ``at_init.disk_space`` for the image."""
    shares = declared_share_bytes(declarations)
    if shares >= disk_at_init:
        raise ValueError(
            f"the shares of the service are {shares} bytes and at_init.disk_space is "
            f"{disk_at_init} bytes: it includes the image and the shares, so it must be larger"
        )


def check_disk_descriptor(service: celaut.Service) -> None:
    """Refuse a disk descriptor that does not agree with the shares of the service:
    ``disk-with-shares`` with a share that counts in its disk, ``disk`` with none.

    Raises ``ValueError``. A service whose tree this node does not hold is not judged."""
    try:
        load_container_filesystem(service)
    except FilesystemNotStored:
        return
    declarations = declarations_for_service(service)
    shares = any(map(counts_in_disk, declarations))
    bibliography = descriptor_file.bibliography_of(service)
    resources = service.container.resources
    wrong = "disk" if shares else "disk-with-shares"
    for where, listed in (("at_init", resources.at_init), ("at_most", resources.at_most)):
        if wrong in quantities.disk_formals_of(listed, bibliography):
            raise ValueError(
                f"resources.{where} has the descriptor {wrong}, but the service "
                f"{'has' if shares else 'has no'} shares that are a part of its disk"
            )
    if shares:
        disk_at_init = quantities.local_resources(resources, bibliography).at_init.disk_space
        require_room_for_the_image(declarations, int(disk_at_init))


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
