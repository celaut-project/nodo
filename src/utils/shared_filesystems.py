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
* ``role=network`` — shared with the members of a network (``network=<tag>``).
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

* ``role=network`` and ``network=<tag>`` — this directory is shared with every instance that
  declares the same network (the network entry of ``Service.network`` that
  carries ``<tag>``) and the same name, variable and value.

A network share is **symmetric**: it has no owner and no ``shared``/``guest``
sides. The first member that materializes it seeds it with its own packaged
subtree, and it is removed when its last member stops. Its id::

    share_id = H("network", tag, formal, name, share_env, discriminator)

``formal`` is the network's ``formal`` after ``${VAR}`` substitution, or empty
when it declares none. It is not compared with ``match_networks``: that relation
is not transitive (one common tag is enough), so it cannot give one id. A side
that declares a ``formal`` and a side that declares none are two shares.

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
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional

from protos import celaut_pb2 as celaut
from src.manager.network_templates import Missing, substitute
from src.utils import config_file, descriptor_file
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
    network: str = ""  # share_network: tag of the network that scopes the share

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
    network: str = ""    # tag of the scoping network, "" for a parent share

    def describe(self) -> str:
        env_part = f", {self.env}={self.discriminator or '<unset>'}" if self.env else ""
        network_part = f" in network '{self.network}'" if self.network else ""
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
        network=value.get("network", ""),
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
    networks = sorted({d.network for d in declarations if d.network})
    for side, group in (
        ("shared", [d for d in declarations if d.shared]),
        ("guest", [d for d in declarations if d.guest]),
        *(
            (f"shared in network '{n}'", [d for d in declarations if d.network == n])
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
    share, or a ``share_network`` naming a network the service does not declare.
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
    (share_network=<tag>)."""
    return [d for d in declarations_for_service(service) if d.network]


def service_requires_parent_colocation(service: celaut.Service) -> bool:
    """True if the service imports any directory from its parent and therefore
    must be scheduled on the same node as that parent."""
    return bool(guest_dirs(service))


def declared_network(
    service: celaut.Service, tag: str
) -> Optional[celaut.Service.Network]:
    """The first entry of ``Service.network`` that carries ``tag``, if any.

    The tags of one entry are synonyms for one destination (see
    ``docs/NETWORKS.md``), so the entry that carries the tag is the network the
    share is scoped to, with its ``formal``.
    """
    from src.utils.network_domain import names_of
    for network in service.network:
        if tag in names_of(network, descriptor_file.bibliography_of(service)):
            return network
    return None


def _reject_undeclared_networks(
    service: celaut.Service, declarations: List[SharedDir]
) -> None:
    """Refuse a ``share_network`` that names a network the service does not declare.

    A network share is a channel inside a communication domain. A service that
    does not declare the domain asks for no peers there, so the share would be the
    only channel into it: that is the isolation ``Service.Network`` gives, broken
    over disk. Decidable from the spec alone, so the packer refuses it too.
    """
    for d in declarations:
        if d.network and declared_network(service, d.network) is None:
            raise ValueError(
                f"directory '{d.path}' is shared in network '{d.network}', but the "
                f"service declares no network with that tag in Service.network"
            )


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
    material = b"".join(len(field).to_bytes(4, "big") + field for field in fields)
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
    network_tag: str,
    formal: bytes,
    name: str,
    env: str = "",
    discriminator: str = "",
) -> str:
    """Stable content id of a network shared directory (#268).

    The network takes the place of the parent instance: ``network_tag`` is the
    tag the declaration names and ``formal`` the network's ``formal`` with every
    ``${VAR}`` already substituted (empty when it declares none). Every member
    that declares the same network, name, variable and value derives this id,
    whichever node and whichever parent it runs under.
    """
    if not network_tag:
        raise ValueError("network_tag is required to identify a network share")
    return _hash_fields(
        _NETWORK_DOMAIN.encode("utf-8"),
        network_tag.encode("utf-8"),
        bytes(formal),
        name.encode("utf-8"),
        env.encode("utf-8"),
        discriminator.encode("utf-8"),
    )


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


def network_share_ref(
    service: celaut.Service,
    declaration: SharedDir,
    env_values: Optional[Mapping[str, bytes]] = None,
) -> ShareRef:
    """Resolve one ``share_network`` declaration into a :class:`ShareRef`.

    Raises ``ValueError`` when the service does not declare the network, and
    :class:`UnresolvedNetworkShare` when its ``formal`` cannot be completed from
    ``env_values``.
    """
    network = declared_network(service, declaration.network)
    if network is None:
        raise ValueError(
            f"directory '{declaration.path}' is shared in network "
            f"'{declaration.network}', but the service declares no network with that tag"
        )
    formal = substitute(bytes(network.domain.value), dict(env_values or {}))
    if isinstance(formal, Missing):
        problems = [f"unset: {', '.join(formal.variables)}"] if formal.variables else []
        problems.extend(formal.malformed)
        raise UnresolvedNetworkShare(
            f"directory '{declaration.path}' is shared in network "
            f"'{declaration.network}', whose formal is not complete "
            f"({'; '.join(problems)}). The share's identity includes the "
            f"network, so the instance cannot be placed in it."
        )
    discriminator = share_discriminator(declaration, env_values)
    return ShareRef(
        share_id=network_share_id(
            declaration.network,
            formal,
            declaration.share_name,
            declaration.env,
            discriminator,
        ),
        name=declaration.share_name,
        env=declaration.env,
        discriminator=discriminator,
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
