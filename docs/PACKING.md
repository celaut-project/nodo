# Packing Services (Service Configuration Guide)

> **This document** is the canonical packing reference for Nodo. It defines the
> input format `nodo pack` expects: the project layout, `pack_config.json`,
> `service.json`, and the `Dockerfile` rules. It was promoted here from
> `src/commands/packer/zip_with_dockerfile/README.md` so it is discoverable next
> to the other docs; that path now just points here. Linked from
> [`USAGE.md`](USAGE.md) (the `pack` command) and the project `README.md`.

> **Where the build happens:** by default nodo does **not** build services
> locally. `nodo pack` sends your project archive to an external
> **packer-service** (a Celaut microVM that runs `docker buildx` inside a sealed
> VM, so Docker is never installed on your host) and imports the returned
> `.celaut.bee`. Reference the packer by its published service id under
> `core_services` in `config.yaml` — the single source of truth
> (`core_services: { packer: "<id>" }`). nodo launches an instance
> on demand if none is running (or reuses one you started with `nodo execute`) —
> nodo resolves that instance's `ip:port` automatically.
> When nodo needs to download the packer it uses `packer.PACKER_SOURCE_URL` if
> set, otherwise the source-application core service. Use
> `packer.PACKER_SERVICE_URL` only to override with an out-of-band packer.
>
> Setting `packer.local: true` in `config.yaml` switches to a **local** backend
> that builds on this host with nodo's own rootless BuildKit toolchain (provisioned
> on demand via `bash/install_buildkit.sh`, independent of any host Docker). Either
> way you author the `Dockerfile`/`service.json` exactly as described below — the
> `docker buildx` mechanics in *Service Preparation Process* run inside the
> packer-service microVM (default) or the isolated local toolchain (`packer.local`).

## Table of Contents
1. [Directory Structure](#directory-structure)
2. [Configuration Files](#configuration-files)
3. [pack_config.json - Complete Reference](#pack_configjson---complete-reference)
4. [service.json - Complete Reference](#servicejson---complete-reference)
5. [Dockerfile - Complete Reference](#dockerfile---complete-reference)
6. [Service Preparation Process](#service-preparation-process)
7. [Best Practices](#best-practices)
8. [Common Issues and Solutions](#common-issues-and-solutions)

---

## Directory Structure

A service can be structured in two main ways:

### Option 1: Configuration in `.service` directory (Recommended)
```
my-service/
├── .service/
│   ├── Dockerfile
│   ├── service.json
│   ├── pack_config.json
│   └── .dockerignore
├── src/
│   └── app.py
├── tests/
│   └── test_app.py
├── requirements.txt
└── README.md
```

### Option 2: Root Configuration (Simple)
```
my-service/
├── Dockerfile
├── service.json
├── .dockerignore
├── src/
│   └── app.py
└── requirements.txt
```

> **Note:** When using Option 2, the script will automatically:
> 1. Create the `.service` directory
> 2. Copy `Dockerfile` and `service.json` to `.service`
> 3. Create a default `pack_config.json` with `{"ignore": []}`
> 4. Read `.dockerignore` and merge its lines into `pack_config.json → ignore`
>    (the file itself is not copied, so Docker never sees it)
>
> Both structures will end up properly organized in `.service` during the build process.

---

## Configuration Files

### Overview

| File | Required | Location | Purpose |
|------|----------|----------|---------|
| `pack_config.json` | No (auto-created) | `.service/` or root | Main build and packaging configuration |
| `Dockerfile` | Yes | `.service/` or root | Docker image build instructions |
| `service.json` | Yes | `.service/` or root | Service metadata and runtime configuration |
| `.dockerignore` | No | `.service/` or root | Docker build exclusions |

---

## pack_config.json - Complete Reference

The `pack_config.json` is the central configuration file that controls how your service is built and packaged.

### Full Example

```json
{
    "service_dependencies_directory": "__services__",
    "metadata_dependencies_directory": "__metadata__",
    "blocks_directory": "__block__",
    "zip": true,
    "ignore_loadable_protobuf": true,
    "dependencies": {
        "MY_DEP": "dependencies/my-dependency",
        "ANOTHER_DEP": "https://github.com/org/another-dep"
    },
    "dependencies_env": true,
    "include": [
        "protos",
        "src",
        "__init__.py",
        "start.sh",
        ".service/pack_config.json"
    ],
    "ignore": [
        "tests/",
        "*.pyc",
        "__pycache__",
        ".env"
    ]
}
```

---

### Configuration Options Reference

#### `include`
- **Type:** `array of strings`
- **Required:** No
- **Description:** Specifies exactly which files and directories to include in the build. When defined, **only** the listed items will be included. If omitted, all files (except those in `ignore`) will be included.

**Example — Including specific files and directories:**
```json
{
    "include": [
        "src",
        "protos",
        "__init__.py",
        "start.sh",
        "requirements.txt",
        ".service/pack_config.json"
    ]
}
```

> **Tip:** Use `include` when you want precise control over what goes into your package.

---

#### `ignore`
- **Type:** `array of strings`
- **Required:** No
- **Default:** `[]`
- **Description:** List of files or directory patterns to exclude from the build. Each pattern is matched **recursively** against every path under the packaged source directory, so a pattern like `*.pyc` or `__pycache__/` also removes nested matches (e.g. `src/foo.pyc`, `src/__pycache__/`). Matching is filename/glob based (via `rglob`), not a full re-implementation of the `.dockerignore` specification. Trailing slashes on directory patterns are tolerated, and blank lines, comments (`#`), and negation patterns (`!keep.txt`) are skipped. Patterns in `.dockerignore` are automatically merged into this list.

**Example:**
```json
{
    "ignore": [
        "tests/",
        "*.pyc",
        "__pycache__/",
        ".env",
        "*.md",
        ".git/"
    ]
}
```

> **Note:** `ignore` and `.dockerignore` patterns are merged automatically. Avoid duplicating patterns between both files.

---

#### `dependencies`
- **Type:** `object (dict)` or `array`
- **Required:** No
- **Description:** Specifies the service's dependencies and their source paths. Dependencies can be:
  - A **local path** relative to the project root
  - A **Git repository URL** (must contain `http`)
  - A **registry entry** (already packed service hash/identifier)

**Example — Dictionary format (recommended):**
```json
{
    "dependencies": {
        "REGRESSION_MODEL": "dependencies/regression_cnf",
        "DATA_GENERATOR": "dependencies/random_cnf_generator",
        "REMOTE_DEP": "https://github.com/my-org/my-dependency"
    }
}
```

**Example — Array format:**
```json
{
    "dependencies": [
        "dependencies/regression_cnf",
        "dependencies/random_cnf_generator"
    ]
}
```

> ⚠️ **Warning:** Array format cannot be used together with `dependencies_env: true`. Use dictionary format when environment variable mapping is required.

**Dependency resolution order:**
1. Check if the dependency exists in the **service registry** directly
2. If not found and the path contains `http` → treat as **Git URL**
3. If not found and no `http` → treat as **local path relative to project root**, and pack it on the fly

---

#### `dependencies_env`
- **Type:** `boolean`
- **Required:** No
- **Default:** `false`
- **Description:** When `true`, generates a `.dependencies` file inside the service package mapping each dependency key to its resolved identifier.

**Example:**
```json
{
    "dependencies": {
        "REGRESSION_MODEL": "dependencies/regression_cnf"
    },
    "dependencies_env": true
}
```

**Generated `.dependencies` file:**
```env
REGRESSION_MODEL=abc123hashvalue
DATA_GENERATOR=def456hashvalue
```

> **Note:** Requires `dependencies` to be a dictionary, not an array.

---

#### `service_dependencies_directory`
- **Type:** `string`
- **Required:** No (required if `dependencies` is defined)
- **Description:** Directory name inside the package where service dependencies will be copied.

```json
{
    "service_dependencies_directory": "__services__"
}
```

---

#### `metadata_dependencies_directory`
- **Type:** `string`
- **Required:** No
- **Description:** Directory name inside the package where metadata files associated with dependencies will be stored.

```json
{
    "metadata_dependencies_directory": "__metadata__"
}
```

---

#### `blocks_directory`
- **Type:** `string`
- **Required:** No
- **Description:** Directory name where block files referenced by dependencies will be stored. Blocks are resolved automatically from each dependency's `_.json` manifest, at every depth: a block that is a multiblock directory brings the blocks that its own `_.json` names. The service needs all of them to send the dependency to a node that does not have it.

```json
{
    "blocks_directory": "__block__"
}
```

---

#### `zip`
- **Type:** `boolean`
- **Required:** No
- **Default:** `false`
- **Description:** When `true`, compresses the dependency directories into a single `services.zip` file and removes the originals.

**With `zip: true`:**
```
service/
├── src/
├── services.zip   ← Contains __services__, __metadata__, __block__
└── start.sh
```

**With `zip: false`:**
```
service/
├── src/
├── __services__/
├── __metadata__/
├── __block__/
└── start.sh
```

---

#### `ignore_loadable_protobuf`
- **Type:** `boolean`
- **Required:** No
- **Default:** `false`
- **Description:** When `true`, the `wbp.bin` file (compiled protobuf binary) is removed from each dependency after it is copied into the package. In this file, each text of a bibliography of 64 KiB or more is a pointer to its block. The bytes of the blocks are in the same package.

```json
{
    "ignore_loadable_protobuf": true
}
```

| Scenario | Recommended Value |
|----------|-------------------|
| You need the compiled protobuf in dependencies | `false` (default) |
| You want to reduce package size | `true` |
| The consuming service recompiles protobufs | `true` |

---

### Complete pack_config.json Examples

#### Minimal (no dependencies)
```json
{
    "ignore": ["tests/", "*.pyc", "__pycache__/"]
}
```

#### Service with local dependencies
```json
{
    "service_dependencies_directory": "__services__",
    "metadata_dependencies_directory": "__metadata__",
    "blocks_directory": "__block__",
    "dependencies": {
        "REGRESSION": "dependencies/regression_cnf",
        "RANDOM": "dependencies/random_cnf_generator"
    },
    "dependencies_env": true,
    "include": ["src", "start.sh", ".service/pack_config.json"]
}
```

#### Service with remote dependencies, zipping and protobuf stripping
```json
{
    "service_dependencies_directory": "__services__",
    "metadata_dependencies_directory": "__metadata__",
    "blocks_directory": "__block__",
    "zip": true,
    "ignore_loadable_protobuf": true,
    "dependencies": {
        "MODEL_SERVICE": "https://github.com/my-org/model-service",
        "DATA_SERVICE": "https://github.com/my-org/data-service"
    },
    "dependencies_env": true,
    "include": ["protos", "src", "__init__.py", "start.sh", ".service/pack_config.json"],
    "ignore": ["tests/", "*.pyc", "__pycache__/"]
}
```

---

## service.json - Complete Reference

The `service.json` file defines **runtime metadata** for the service: its architecture, resource requirements, entrypoint, API slots, network configuration, and environment variables. This file is parsed by the packer to build the `celaut` protobuf specification.

### Full Example

```json
{
    "tag": "my-service",
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 52428800,
            "disk_space": 1073741824,
            "cpu_period": 100000,
            "cpu_quota": 50000,
            "blkio_weight": 100
        },
        "at_most": {
            "mem_limit": 524288000,
            "disk_space": 5368709120,
            "cpu_period": 100000,
            "cpu_quota": 200000,
            "blkio_weight": 500
        }
    },
    "init": {
        "entry_path": ["usr", "local", "bin", "start.sh"]
    },
    "api": [
        {
            "port": 8080,
            "transport": "tcp",
            "protocol": ["http2", "grpc"],
            "mu_per_call": {
                "MyMethod": 100,
                "HeavyMethod": 500
            }
        }
    ],
    "envs": ["MY_ENV_VAR"],
    "network": [
        {
            "tags": ["*"]
        }
    ],
    "initial_environment_workload": [
        {
            "any_of": [
                {
                    "workloads": [
                        {
                            "count": 2,
                            "dependency": {
                                "hash": [
                                    "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
                                ],
                                "service": {
                                    "container": {
                                        "resources": {
                                            "at_init": { "mem_limit": 268435456 },
                                            "at_most": { "mem_limit": 536870912 }
                                        }
                                    }
                                }
                            }
                        }
                    ]
                }
            ]
        }
    ]
}
```

---

### service.json Fields Reference

#### `tag`
- **Type:** `string` or `array of strings`
- **Required:** No
- **Description:** Human-readable name(s) for the service. Used as metadata tags for identification. Does not affect runtime behaviour.

```json
{ "tag": "my-awesome-service" }
```
```json
{ "tag": ["my-service", "v2", "stable"] }
```

---

#### `architecture`
- **Type:** `string`
- **Required:** Yes
- **Description:** Target platform architecture for the Docker build. Must match one of the supported architectures configured in the packer.

| Common values | Description |
|---------------|-------------|
| `linux/amd64` | 64-bit x86 Linux |
| `linux/arm64` | 64-bit ARM Linux |
| `linux/arm/v7` | 32-bit ARM Linux |

```json
{ "architecture": "linux/amd64" }
```

The packer writes the formal of the most general architecture that the binaries meet:
`linux-amd64` for `linux/amd64`, and `linux-arm64-any-page` for `linux/arm64` (the software
reads the page size when it runs). A node announces this one and the more exact ones, so every
node of the architecture runs the service.

> ⚠️ **The architecture must match the host machine running the packer**, unless cross-compilation is explicitly supported and configured. If the architecture is not supported or does not match, the packer will raise an error and abort.

---

#### `resources`
- **Type:** `object`
- **Required:** No
- **Description:** Defines resource constraints for the service container. Contains two sub-objects:
  - `at_init`: Resources allocated when the service starts
  - `at_most`: Maximum resources the service can use

> `at_most` values are automatically clamped to be **at least as high** as `at_init` values.

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `mem_limit` | int (bytes) | `10_000_000` (10 MB) | Memory limit |
| `disk_space` | int (bytes) | `2_000_000_000` (2 GB) | `at_init`: the disk of the service at its start, for its files and its writes. The build fails if the files are larger. `at_most`: the most that an instance can use during its life |
| `cpu_period` | int (microseconds) | `0` (no limit) | CPU CFS period |
| `cpu_quota` | int (microseconds) | `0` (no limit) | CPU CFS quota |
| `blkio_weight` | int | `0` (no limit) | Block I/O weight |
| `benchmark` | object (`{primitive: int}`) | omitted (no requirement) | Minimum **per-core** benchmark scores, see below |

> A value of `0` means **no limit** for that resource.

##### `benchmark`

`cpu_quota`/`cpu_period` say how many cores a service needs, not how fast one has to be: the
same admitted core is native silicon on one node and software emulation on another.
`benchmark` states the second half, as an object from a named primitive to the least the
service needs of it **on one core, per second**. It composes with the quota rather than
competing with it — "2 cores, each at least 500k integer ops/s" is
`cpu_quota / cpu_period = 2.0` plus `"int_ops_per_sec": 500000`, never a total across cores.

| Key | Unit (per core, per second) | What it stands for |
|-----|-----------------------------|--------------------|
| `int_ops_per_sec` | operations | Integer / branch-heavy throughput |
| `flt_ops_per_sec` | operations | Floating-point throughput |
| `mem_bandwidth_64mib_bytes_per_sec` | bytes | Memory bandwidth over a 64 MiB working set |
| `mem_bandwidth_256mib_bytes_per_sec` | bytes | Memory bandwidth over a 256 MiB working set |
| `mem_bandwidth_1gib_bytes_per_sec` | bytes | Memory bandwidth over a 1 GiB working set |
| `sha256_hashes_per_sec` | digests | SHA-256 hashing |

- **Only under `at_init`.** `benchmark` is a minimum, and a minimum is what `at_init`
  states; that is the half admission enforces. Under `at_most` it would mean nothing, so the
  packer refuses it — and refuses the field's old name, `min_benchmark`, and the old
  memory-bandwidth keys `mem_bandwidth_bytes_per_sec` and `mem_bandwidth_working_set_bytes`,
  naming the new ones.
- The key set is `BENCHMARK_KEYS` in `src/utils/benchmark.py`. It is keyed so that a
  new primitive is a new key, never a change to the wire format. On the wire it is a
  list of key/value entries sorted by key (see [`protos/README.md`](../protos/README.md)).
- An **omitted key is no requirement** on that primitive; an omitted `benchmark` is no
  requirement at all, and a service that never mentions it packs to the same bytes as before.
- Values must be **non-negative integers** (JSON numbers, not strings or booleans, at most
  2^64-1). Anything else is a packing error, raised before the image is built.
- A key outside the table is **kept as written**, with a line in the log, never refused: a
  node may know a primitive the packer does not.
- **Memory bandwidth is only comparable over the same amount of memory** — 5 KiB lives in
  cache, 2 GiB does not. So the working set is part of the key: a requirement is held
  against the node's score under the same key, i.e. over the same amount of memory. The
  keys above are the sizes a node measures, but a service may require **any** size as
  `mem_bandwidth_<n><kib|mib|gib>_bytes_per_sec` (say `mem_bandwidth_300mib_bytes_per_sec`):
  the score of another working set is never read. A node that did not measure that size
  refuses the service, like any requirement on a primitive that it did not measure.

**Enforced per architecture.** A node holds the requirement against its own measured
scores for the service's architecture (`benchmark.BY_ARCH` in its `config.yaml`, see
[CONFIG.md](CONFIG.md#benchmark--this-nodes-per-core-scores)) and refuses the service, with
the reason, when a measured score is lower. A requirement on a primitive the node has not
measured (`-1`) is refused too. A node also announces its scores to its peers (`Peer.resources`),
so a peer never asks it to run a service it could not admit. The requirement is carried
intact to every peer the service is delegated to.

```json
{
    "resources": {
        "at_init": {
            "cpu_period": 100000,
            "cpu_quota": 200000,
            "benchmark": {
                "int_ops_per_sec": 500000,
                "mem_bandwidth_1gib_bytes_per_sec": 5000000000
            }
        }
    }
}
```

**Example — Constrained service:**
```json
{
    "resources": {
        "at_init": {
            "mem_limit": 52428800,
            "disk_space": 1073741824,
            "cpu_period": 100000,
            "cpu_quota": 25000
        },
        "at_most": {
            "mem_limit": 209715200,
            "disk_space": 5368709120,
            "cpu_period": 100000,
            "cpu_quota": 100000
        }
    }
}
```

**Example — Unlimited resources (development):**
```json
{
    "resources": {
        "at_init": {},
        "at_most": {}
    }
}
```

---

#### `read_mode` — a read-only rootfs

By default the node builds a service's filesystem as a **writable ext4 image** that gives
`at_init.disk_space` bytes to the service: its files and the space for its writes. The node
adds the structures of ext4 and 4 MiB for the files that it writes at the start, and does
not bill them. If the files occupy more than `at_init.disk_space` (in blocks of 4 KiB),
the build fails. The service can make new files until it has used one inode for each
4 KiB of `at_init.disk_space` below 512 MiB, and for each 16 KiB from 512 MiB, as ext4
does by default. It has at least 1024.

A Celaut service is content-addressed and immutable: its filesystem is fixed by a
hash at pack time and cannot differ between two instances of the same id. Every
property that would make a writable filesystem necessary — a package installed at
runtime, a config edited in place, state that outlives a boot — is a property such a
service does not have. The one thing that genuinely needs to be writable is `/tmp`,
which is a tmpfs.

A service that needs no more than that can say so, and stop paying for the rest, with
a top-level boolean in `service.json`:

```json
{
    "architecture": "linux/amd64",
    "read_only_filesystem": true,
    "init": {
        "entry_path": ["service", "start"]
    }
}
```

| | |
|---|---|
| **Type** | `boolean` |
| **Required** | No |
| **Default** | `false` |

The packer translates that into

```
Service.Container.Filesystem.policies = [
    Policy{ formal = <entry_metadata.formal>, value = "" },
    Policy{ formal = <read_mode.formal>, value = "ro" },
]
```

The `entry_metadata` policy is always there, with or without `read_mode`: see
[`entry_metadata`](#entry_metadata--per-entry-metadata). The packer sorts the list by
`formal`, so the order above is only an example.

That is a policy on the **filesystem itself** — a sibling of `branch`, distinct from
the per-entry `ItemBranch.xattrs` — and only on the one `Container.filesystem` points
at. A nested `Filesystem` (a subdirectory) is not separately mounted, so it can have no
policy: a node refuses a service that has one there, and the packer does not write one.
The definition of the setting is [`contract/descriptors/policies/filesystem_root/read_mode.descriptor`](../contract/descriptors/policies/filesystem_root/read_mode.descriptor).
Absent means `"rw"`, so a service that does not use it gets no `read_mode` policy;
any value other than `"rw"` or `"ro"` is refused rather than resolved to a default.
A service with `read_only_filesystem: true` gets a new service id: services packed
before #670 must be packed again. (Every service that is packed again gets a new id
anyway, because of `entry_metadata`.)

`read_only_filesystem: false`, and the property being absent, are the same thing: the
packer writes **no** `read_mode` policy at all rather than `"rw"`. Absent already means
`rw` to every reader, and the filesystem tree is hashed into the service id — so
writing the default would add a policy to the tree for no change in meaning.

The value must be a JSON boolean. A string `"true"` is a packer error naming the
field, not a yes: accepting it would mean accepting `"false"` as truthy too, and
building a service the opposite way round from the one its author declared — the same
reason `read_mode` itself refuses a value it does not recognise. The error is raised
when `service.json` is read, before the image is built.

**What changes for a `ro` service**

| | `rw` (default) | `ro` |
|---|---|---|
| image | `mkfs.ext4`, gives `at_init.disk_space` to the service | `mkfs.erofs` or `mksquashfs`, sized to its contents |
| `at_init.disk_space` | the disk of the service; the build is refused if the files are larger | a ceiling for the files and the image |
| billed disk | `at_init.disk_space` | the built image |
| guest mount | `rw` | `ro`, plus tmpfs on `/tmp` and `/run` |
| filesystem metadata | optional per entry, when the root declares `entry_metadata` | **required on every entry**, and the root must declare `entry_metadata` |

That last row is the cost of the rest. The metadata keys (`mode`, `uid`, `gid`,
`mtime_ns`, `device.*`) are normally optional per entry: an entry carrying none of
them falls back to a legacy heuristic that guesses an executable bit from a shebang
or ELF magic. That heuristic cannot restore a uid or a gid, and cannot produce a
device node at all. On a writable image whatever it gets wrong can still be fixed
from inside the guest; on an image with no writable escape hatch it cannot. So for
`read_mode: ro` the keys stop being optional, and a tree missing any of them is
refused at build time, naming the path and the missing keys. A tree whose root does
not declare `entry_metadata` is also refused: without that setting the node reads none
of the keys.

**What it saves.** A writable instance is billed for `at_init.disk_space`, with the free
space that it does not use. A read-only one is billed for its image, which is compressed.

**What it requires of the node.** Either `erofs-utils` (`mkfs.erofs`) or
`squashfs-tools` (`mksquashfs`) in `PATH`, and a guest kernel with `CONFIG_EROFS_FS`
/ `CONFIG_SQUASHFS` — both of which the kernels built by `bash/guest-kernel/` carry.
Which of the two tools is used is the node's own choice, not the manifest's (see
`virtualizers.ch.ROOTFS_READ_ONLY_FORMAT`): the service hash covers the declared tree,
not the image bytes built from it, so the format is unobservable from inside the
guest — while pinning one in the manifest would let a node lacking that package
reject a service it is perfectly able to run.

**Shares.** A read-only service can export, inherit or be a member of a shared
filesystem. It mounts every share read-only, so it can read what other instances
write, and it cannot write. The build makes the seed image of a share
from the staged tree, as for a writable service.

**Per-entry metadata is already handled.** The mandatory
`mode`/`uid`/`gid`/`mtime_ns`/`device.*` keys above are not something a
`read_only_filesystem` service has to arrange: this packer writes all of them on
every branch it builds, root and nested alike, for every service. The completeness
gate exists for trees produced by other packers and for services packed before the
metadata contract existed. The packer asserts it anyway before setting the policy, so
that if that ever stops being true it says so rather than shipping a service every
node would refuse.

---

#### `entry_metadata` — per-entry metadata

The packer always writes the policy `entry_metadata` (empty value) on the root
`Filesystem`, because it always writes the seven keys `mode`, `uid`, `gid`, `mtime_ns`,
`device.major`, `device.minor` and `device.is_block` in `ItemBranch.xattrs` of every
entry. The definition is [`contract/descriptors/policies/filesystem_root/entry_metadata.descriptor`](../contract/descriptors/policies/filesystem_root/entry_metadata.descriptor).
Without the policy a node reads no key and refuses a tree where an entry carries one of
them. `read_mode: "ro"` needs the policy and all the keys on every entry. Every repacked
service gets a new service id, also a service that does not use `read_only_filesystem`:
services packed before this change must be packed again.

#### `shared_filesystems`
- **Type:** `array` of objects
- **Required:** No
- **Default:** absent (nothing is written)
- **Description:** Declares directories this service **exports** to the children it launches (`role: "shared"`), **inherits** from the parent that launched it (`role: "guest"`), or **shares** with the members of one of its networks (`role: "network"`). The packer writes the `share` policy described in [SHARED_FILESYSTEMS.md](SHARED_FILESYSTEMS.md) on the directory's `ItemBranch` (`policies`, not `xattrs`), and the node reads it at launch. A service with a share gets a new service id: services packed before #670 must be packed again.

```json
"shared_filesystems": [
  { "path": "/shared", "role": "shared", "size": 1073741824, "tag": "demo-share", "env": "SHARE_ID", "access": "rw" }
]
```

```json
"shared_filesystems": [
  { "path": "/mnt/from-parent", "role": "guest", "tag": "demo-share", "env": "SHARE_ID", "access": "rw" }
]
```

```json
"network": [
  { "tags": ["hdfs"], "formal": { "cluster": "${HDFS_CLUSTER}" } }
],
"shared_filesystems": [
  { "path": "/data", "role": "network", "network": 0, "tag": "hdfs-data" }
]
```

| Field | Required | Becomes | Meaning |
|---|---|---|---|
| `path` | yes | (selects the branch) | Absolute path of the directory, not `/`. |
| `role` | yes | `role=shared`, `role=guest` or `role=network` | `shared` exports, `guest` inherits, `network` shares with the members of a network. |
| `size` | with `role: "shared"`; optional with `role: "network"`; not with `role: "guest"` | `size` | Bytes of the share: a JSON integer above 0. It is a part of `resources.at_init.disk_space`. |
| `network` | with `role: "network"` only | `network` | Position of the network in the `Service.network` that the service packs, from 0: a JSON integer, or its base 10 text with no sign and no leading zero. An entry of `network` with several tags gives one network for each tag, so the position counts networks, not entries. The packer refuses a position that no network has, and a tag. |
| `tag` | no | `tag` | Logical name of the share, used instead of the path. |
| `env` | no | `env` | Environment variable whose value picks the concrete share. |
| `access` | no | `access` | `ro` or `rw` (default `rw`). |

- The directory **must already exist** in the image. The packer does not create it: if it is missing the pack fails and tells you to create it in the Dockerfile (`RUN mkdir -p /shared`), so owner, mode and content stay your decision.
- Types are checked strictly, as with `read_only_filesystem`: a list of objects, a `role` of `shared` or `guest`, strings where strings are expected. Unknown fields and a repeated `path` are refused. This is checked when `service.json` is read, before the image is built.
- The result goes through the same validation the node applies, so declarations cannot nest, names (`tag`, or the path) cannot repeat on one side, `tag` must match `[A-Za-z0-9][A-Za-z0-9._@:+-]*`, and `env` must be a POSIX variable name.
- Absent or empty writes **nothing**, so no existing service gets a new id.
- `read_only_filesystem: true` is allowed with every role (see above). The service mounts its shares read-only.
- The sizes of the shares are a part of `resources.at_init.disk_space`: the root image gets the rest. The pack is refused if the sizes leave nothing for the image. The packer then writes the disk as `disk-with-shares`. See [SHARED_FILESYSTEMS.md](SHARED_FILESYSTEMS.md#accounting).

---

#### `initial_environment_workload` and `possible_environment_workload`
- **Type:** `array` of clauses
- **Required:** No
- **Description:** Declare the **descendant workloads** of the service: the instances that it starts, locally or on other peers. Unlike `resources` (this instance's own needs), these describe its **descendants**. Serialized directly to the `Service` fields of the same names, outside `Service.Container`.
  - `initial_environment_workload` is the load that the service **needs to start**. It is in the admission and in the cost (`EstimatedCost.cost` includes the starts of these children).
  - `possible_environment_workload` is the load that the service **can ask for later**. It is in the admission only: *will it fit, at any time and at any cost?* It has no cost.
- Both fields have one shape, in **conjunctive normal form** over groups (#538):
  - The field is an **AND** of clauses. Every clause must fit.
  - A clause is `{"any_of": [group, ...]}`: an **OR** of groups. One group is enough. The service chooses the group at run time.
  - A group is `{"workloads": [workload, ...]}`: an **AND** of workloads that run at the same time.
  - A workload is `count` concurrent instances of one dependency:

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `count` | int | `1` | Number of concurrent descendant instances of this workload |
| `dependency` | object or `null` | omitted | The descendant service: its identity, a full or partial specification, and where it is |

A workload has **no `resources` field**. Its resources are the ones of its dependency service,
in `dependency.service.container.resources`: `at_init` for the start (its
[`benchmark`](#benchmark) is the minimum score for each core) and `at_most` for the limit
(`mem_limit`, `disk_space`, `cpu_period`, `cpu_quota`, `blkio_weight`; bytes / microseconds;
`0` = no limit). The `service` can be partial: it can carry only the resources and the
architecture. **A workload with no resources is always satisfiable.** The old shape (a list of
scenarios with `workloads`, and `workloads[].resources`) is refused with a message that says
where the field went.

##### `workloads[].dependency`

Every dependency field is optional, but a non-null dependency object must contain at least
one `hash` or an embedded `service`:

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `hash` | array | `[]` | Known content hashes. A string is a SHA3-256 digest in hexadecimal. Object form is `{ "type": "sha3_256", "value": "<hex>" }`; `type` also accepts another configured hash name or hash-id hex. |
| `service` | object | omitted | Full or partial embedded `celaut.Service`, using protobuf JSON structure. For example, resources are under `container.resources`. |
| `is_completed` | bool | `false` | `true` asserts that the embedded `service` is complete and can be checked against the declared hashes. Requires `service`. |
| `on_filesystem` | bool | `false` | `true` declares that the complete dependency artifact is already stored in this service's filesystem (for example as a `.celaut.bee`). This does not copy it automatically; use the existing `pack_config.json` dependency flow to place the artifact in the filesystem. |

`dependency: null` and an omitted `dependency` both leave the protobuf message absent.
The booleans are independent: a service may be embedded, stored on the filesystem, both, or
neither.

**Admission.** At launch, the node checks both fields:

- A workload fits if there is a place, right now, that could run one instance of its shape —
  the limits of `at_most` (of `at_init` when the service gives no `at_most`), the minimum of
  `at_init.benchmark`, and the architecture of `service.container.architecture` (the native one
  of the node asked when it is empty). A node matches the architecture by its formal: it is
  the one of a file of `contract/descriptors/architectures/`, and the tags do not name it (#714).
  A nested service that gives tags and no formal asks for an architecture that no node runs. `at_most.benchmark` has no meaning and is ignored. The
  node uses the same admission gate a service's own `resources.at_most` goes through: first
  locally, then, if `network.DELEGATE_EXECUTION` is on, by asking known peers
  (`GetResourceAvailability`). Every limit is checked, not just memory. The two ends of a
  service's own `resources` are not held against the same thing: `at_init` (`mem_limit` and
  `disk_space`, which the node reserves whole at the start) against what is free right now, and
  `at_most` (where the instance may grow, with no promise about when) against what the machine
  has in total — its RAM and disk, and the operator's ceiling for one instance. A workload
  is asked with one shape, which is read as an `at_most`, so it is held against the total.
  `cpu_quota`/`cpu_period` is held against how many cores the host has at all (a quota is a
  share of time, so a momentary spike is not a reason to refuse), and `blkio_weight` against
  the 10–1000 range cgroups accept.
- A group fits if all its workloads fit.
- A clause fits if at least one of its groups fits. The check stops at the first group that fits.
- The service is admitted if all clauses of both fields fit.

This is an existence check, not a capacity reservation: it does not prove that `count`
concurrent instances, or the workloads of one group, could all run at once, locally or spread
across peers, and it does not hold the capacity it found for later — by the time the service
actually spawns that descendant, the answer could have changed.

**Cost.** Only `initial_environment_workload` has a cost. A service pays the `child_start` of
each child out of its own balance, so the `cost` of `GetServiceEstimatedCost` includes the
builds of the initial children: for each workload, `count` times the build of the child
(`BUILD_MU`, or 0 when the workload gives a `hash` or a complete `service` and the image is built
on the node: with no hash the node cannot look for the image, and it assumes that it is not
built, #638. Declare the `hash` to get the exact price). A group adds up its workloads, a clause costs its dearest group, and
the clauses add up. The balance of a child is not in `cost` (#636): each child gets its
balance in its own `StartService` (with no `initial_mu`, the default of the node that runs
it), and the parent pays it out of its own balance. So fund a parent for more periods than
it needs for itself. A start whose `initial_mu` cannot pay the builds is refused
(`workload_admission.ON_UNDERFUNDED`). Declare the
resources of each initial child: a child with no resources is quoted at the floors of the node,
which is too little for a real service. See [`PRICING.md`](PRICING.md#starting-an-instance).

Three settings under `workload_admission` in `config.yaml` govern it. `POLICY` decides how much
is probed — `fail_fast` (default) stops at the first clause that fits nowhere, `full` probes
every workload so the error names each one — and never changes *what* is admitted.
`ON_UNSATISFIABLE` decides what a clause that fits nowhere means: `reject` (default) refuses
the launch, `warn` logs it and launches anyway, for an operator who would rather risk it than
lose a launch to a reading taken at a busy instant. `ON_UNDERFUNDED` decides what a start
means whose `initial_mu` cannot pay the initial children: `reject` (default) or `warn`.

The examples below are single workloads; put them in `{"any_of": [{"workloads": [...]}]}`.

**Hash-only dependency — resolve by content identity** (no resources: always satisfiable, and quoted at the floors):

```json
{
    "count": 1,
    "dependency": {
        "hash": [
            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        ]
    }
}
```

**Filesystem-backed dependency:**

```json
{
    "count": 1,
    "dependency": {
        "hash": [
            { "type": "sha3_256", "value": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef" }
        ],
        "on_filesystem": true
    }
}
```

**Partial service projection — scheduler-relevant fields only:**

```json
{
    "count": 1,
    "dependency": {
        "hash": ["0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"],
        "service": {
            "container": {
                "resources": {
                    "at_init": { "mem_limit": 536870912 },
                    "at_most": { "mem_limit": 1073741824 }
                }
            },
            "possible_environment_workload": [
                {
                    "any_of": [
                        {
                            "workloads": [
                                {
                                    "count": 2,
                                    "dependency": {
                                        "service": {
                                            "container": { "resources": { "at_most": { "mem_limit": 268435456 } } }
                                        }
                                    }
                                }
                            ]
                        }
                    ]
                }
            ]
        },
        "is_completed": false
    }
}
```

**Complete service embedded in the parent specification:**

```json
{
    "count": 1,
    "dependency": {
        "hash": ["0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"],
        "service": {
            "prose": "Complete dependency specification",
            "container": {
                "filesystem": "<base64 protobuf bytes>",
                "init": { "entry_path": ["service", "start"] },
                "resources": {
                    "at_init": { "mem_limit": 536870912 },
                    "at_most": { "mem_limit": 1073741824 }
                }
            }
        },
        "is_completed": true,
        "on_filesystem": false
    }
}
```

The special `dependency.hash` values are hexadecimal for operator convenience. Other
protobuf `bytes` fields inside `dependency.service` (such as `container.filesystem`) use
standard protobuf JSON base64 encoding.

**Example — `(G1 or G2) and G3` at the start.** `G1` = one instance of 3 GiB and one of 4 GiB,
`G2` = two instances of 1 GiB and 4 vCPU, `G3` = four instances of 2 GiB and 2 vCPU. Resources
are shortened to `at_most`. The service is admitted when `G3` fits and `G1` or `G2` fits. The
starts of its children in `cost` are the dearer of `G1` and `G2`, plus `G3` (priced from `at_init`; with
`at_most` only, as here, each child is priced at the floors of the node).

```json
{
    "initial_environment_workload": [
        { "any_of": [
            { "workloads": [
                { "count": 1, "dependency": { "service": { "container": { "resources": { "at_most": { "mem_limit": 3221225472 } } } } } },
                { "count": 1, "dependency": { "service": { "container": { "resources": { "at_most": { "mem_limit": 4294967296 } } } } } }
            ] },
            { "workloads": [
                { "count": 2, "dependency": { "service": { "container": { "resources": { "at_most": { "mem_limit": 1073741824, "cpu_period": 100000, "cpu_quota": 400000 } } } } } }
            ] }
        ] },
        { "any_of": [
            { "workloads": [
                { "count": 4, "dependency": { "service": { "container": { "resources": { "at_most": { "mem_limit": 2147483648, "cpu_period": 100000, "cpu_quota": 200000 } } } } } }
            ] }
        ] }
    ]
}
```

A service whose children only fit one at a time puts each child in its own group of one clause
(OR); a service that needs them all at the same time puts them in one group (AND).

---

#### `init`
- **Type:** `object`
- **Required:** No
- **Description:** Defines the container entrypoint.

| Field | Type | Description |
|-------|------|-------------|
| `entry_path` | `string` or `array` | Path segments to the entrypoint binary or script |

**`entry_path` formats — all equivalent:**
```json
{ "init": { "entry_path": "usr/local/bin/start.sh" } }
{ "init": { "entry_path": ["usr", "local", "bin", "start.sh"] } }
{ "init": { "entry_path": "/usr/local/bin/start.sh" } }
```

> Path segments are normalized automatically: leading/trailing slashes are stripped and the path is split into individual components. All three formats above produce the same result: `["usr", "local", "bin", "start.sh"]`.

> ⚠️ **Packs fine, but never runs without it.** Only `architecture` is a hard requirement for *packing* — a service with no `init.entry_path` packs successfully. But at runtime `resolve_entrypoint_path` raises `entry_path is empty.`, so the service can **never** start. Always set `init.entry_path`.
>
> **`entry_path` constraints** (enforced at runtime): it must be a **single** path — no whitespace, no `.` or `..` segments, and no CLI arguments appended (the entry path is a path only, not a command line). Put any flags or arguments inside your entrypoint script instead.

> `init.xattrs` was removed (#670). The node never read it, and the packer refuses a `service.json` that has it. A setting of the start is a policy, and none is defined yet.

**Legacy compatibility — `entrypoint` field:**

The older `entrypoint` top-level field is still supported and will be automatically mapped to `init.entry_path` if `init` is not defined:

```json
{ "entrypoint": "/usr/local/bin/start.sh" }
```

> ⚠️ The `entrypoint` field is deprecated. Use `init.entry_path` in new services.

---

#### `config_file`
- **Type:** `boolean`
- **Required:** No
- **Default:** none (no configuration file)
- **Description:** Asks for the setting `config-file` (the policy `policies/container_init/config-file` in `Container.Init.policies`, issue #712). The node writes the `ConfigurationFile` of the instance to a file, one time, before the first process of the instance starts. The service reads it to find the gateway of the node, the peers of its networks, its resources and its devices.

There is no default. `true` writes the setting, with the value `/__config__`: the author does not choose the path. No key, or `false`, writes no setting, and the node gives the instance no configuration file. The packer refuses any other value. The key `config_declaration` was removed: the packer ignores it, so use `config_file: true`. The formal of the setting gives the format of the file: the message `ConfigurationFile` of `celaut.proto`, in the wire encoding of protobuf. `Service.schema` does not give it: it is the schema of the message `Service`.

The file has no descriptor. Each `Descriptor` in it is only its id, `<type>:<digest>`, as one text part, and each `bibliography` is empty. The `offer` of the `Configuration` is not in the file. The id of a file of the contract is the one of [`INDEX.md`](../contract/descriptors/INDEX.md). Include in the image each descriptor that the service needs: a service cannot understand an id whose descriptor it does not have.

```json
{
    "config_file": true
}
```

A service that reads the configuration file (the gateway, the peers of its networks, its resources, its devices, the values of `envs`) needs this key. The sections of `envs`, `network` and `uses_gateway` write "`__config__`" for the file that the key asks for. A service with no key gets no file. The path `/__config__` is the only one that a read-only root filesystem carries: the node refuses a service with a read-only root filesystem and any other path. The node also refuses a service whose image already has an entry at the path.

---

#### `uses_gateway`
- **Type:** `boolean`
- **Required:** No
- **Default:** `false`
- **Description:** Declares that the service uses the gateway of the node (issue #648). With `true`, the packer writes the stack of the gateway in `container.node_protocol_stack`: `http2`, `grpc`, `bee-rpc`, `celaut-gateway`. The last layer lists all the RPCs, so the service can use all of them. With no key or `false`, the stack is empty. The service does not modify its resources and does not request a dependency execution. The node gives it no access to the gateway: no firewall rule to its ports, and no `gateway` in its `__config__`. The key `node_protocol_stack` is not valid in `service.json`.

```json
{
    "uses_gateway": true
}
```

A later version can name only some RPCs. The key stays a boolean until then.

---

#### `notice`
- **Type:** `integer`, 0 or more: seconds
- **Required:** No
- **Default:** none (no notice)
- **Description:** Asks for the setting `notice` (the policy `policies/container_init/notice` in `Container.Init.policies`, issue #645). Before the node stops the service or hibernates it, it writes one line to `/dev/hvc0`, and gives the service time to flush its state, close its connections and exit.

The value is the smallest number of seconds that the service needs between the line and the stop. A node that gives fewer seconds (`instances.STOP_GRACE_SECONDS`) refuses the service: it does not wait longer for one service. `0` asks for the line only: a node can stop the service at the same time. There is no default. No key writes no setting, and the node stops the service at once. The packer refuses any other value, `true` and `false` too. The key `notice_declaration` was removed: the packer refuses it. The formal of the setting gives the device, the verbs and the form of the lines; the service cannot change them. The node refuses a setting with a value that is not a whole number in base 10.

```json
{
    "notice": 10
}
```

**The lines.** Text, one message per line, `VERB <t>\n`, where `<t>` is the unix time, in seconds, after which the node stops the VM whatever happens:

| Line | When |
|---|---|
| `STOP <t>` | The node stops it: its father asks for it (`StopService`), `nodo kill`, `nodo burnall`, the activity window closes with `ON_CLOSE: stop`, it cannot pay and the node has no grace period (`instances.SUSPENDED_GRACE_SECONDS: 0`), its start failed or its caller went away, a hibernation failed, or the node stops its own low-demand or benchmark service |
| `HIBERNATE <t>` | The father hibernates it, the activity window closes with `ON_CLOSE: hibernate`, or it cannot pay and the node suspends it for the grace period. The VM stops and the disk is kept; at the wake, the entrypoint runs again on the same disk. |

Ignore a verb that you do not know: a later node can add verbs. The node stops or hibernates the instance at `<t>`, or when the VM ends if that is earlier, as it did before. `StopService` and `nodo kill` wait until the instance is stopped, and then answer: the `Refund` of `StopService` is the leftover of the instance. If the node cannot stop the instance, `StopService` returns an error. A service with no notice is stopped at once. A hibernation that a father asks for does not wait: the node marks the instance, writes the line and answers, and the maintenance tick ends it at `<t>`. The wait is `instances.STOP_GRACE_SECONDS` of the node (15 seconds by default, see `docs/CONFIG.md`); the service cannot get more. With 0, `<t>` is the present time and the stop comes at once. To say "done" before `<t>`, end the VM: the entrypoint (PID 1) exits, or the service powers the guest off (`poweroff -f`). The node sees it within about a second. The instance is alive and charged during the wait.

If the node cannot write the line (for example, the console of the VM does not answer), it logs the failure and still waits for the whole `<t>` before it stops the instance: a service that declared the notice is never stopped before the limit because of a failed write. If the service ends its VM, the wait ends. If a hibernation fails when the wait is over, the node writes `STOP` and stops the instance after a second wait. The reason of that stop is `hibernation_failed` when the father asked for the hibernation, and `activity_window` when the activity window caused it.

An instance that cannot pay does not pay the seconds of the wait. A top-up during the wait does not cancel the stop, because the service has the line already: a suspended instance starts again in the next pass, and the MU of a stopped one go back to its father.

No notice is written when the instance asks for its own hibernation (it already knows). An instance that has no process gets no notice: one that is suspended or hibernated already, or one whose VM was lost or panicked.

**How to read the device.** `/dev/hvc0` is a tty in canonical mode: a `read` returns one line.

- Open it **once**, when the service starts, and keep it open for the whole life of the service. A line that arrives while no process holds the device open can be lost, so do not open it again for each line.
- Read it with plain `read(2)` calls, line by line: the shell `read` builtin, or an unbuffered file in Python. Do not use `cat /dev/hvc0 | ...` or `head -n1 /dev/hvc0` with busybox: on a real guest they gave the first line seconds late, or never returned.
- Open it with `O_NOCTTY`, or ignore `SIGHUP`. The node opens and closes its side of the console for each line; in our tests that never hung up the guest tty, but a process whose controlling tty is `/dev/hvc0` would get `SIGHUP` on a hangup and die.
- The tty echoes what it reads, so the node gets its own line back. The node reads what the guest writes to the device, throws it away (64 KiB at most each time) and never parses it. Do not write to the device.

A shell entrypoint (busybox `sh`), PID 1, that runs the application and stops it on a notice:

```sh
#!/bin/sh
/app/server &                 # the application
APP=$!
trap '' HUP                   # a hangup of the tty never kills PID 1
# Open /dev/hvc0 once, read it line by line.
while IFS= read -r line; do
  set -- $line
  case "$1" in
    STOP|HIBERNATE)
      kill -TERM "$APP"       # flush and close, before $2 (the unix time of the hard stop)
      wait "$APP"
      exit 0;;                # PID 1 exits: the node ends the wait now
    *) ;;                     # a verb that this service does not know: ignore it
  esac
done < /dev/hvc0              # no /dev/hvc0 (an older node): the loop is skipped
wait "$APP"
```

The same in Python, in a thread, so that the service keeps working until the line comes:

```python
import os, threading

def watch_notices(on_notice):
    """Calls on_notice(verb, deadline) for STOP and HIBERNATE. Open once, keep open."""
    try:
        fd = os.open("/dev/hvc0", os.O_RDONLY | os.O_NOCTTY)
    except FileNotFoundError:
        return                                    # an older node: no notices
    with open(fd, "rb", buffering=0) as hvc:      # unbuffered: one read(2) per line
        for raw in hvc:
            parts = raw.decode("ascii", "replace").split()
            if len(parts) >= 2 and parts[0] in ("STOP", "HIBERNATE"):
                on_notice(parts[0], int(parts[1]))
            # any other verb: ignore it

def on_notice(verb, deadline):
    save_state()                                  # before `deadline`
    os._exit(0)                                   # PID 1 exits: the node ends the wait now

threading.Thread(target=watch_notices, args=(on_notice,), daemon=True).start()
```

**Two consequences of the default.** Both are accepted:

1. **A service that is packed with the declaration gets no notice on a node from before the notice.** Such a node does not know the field. It runs the service with no `/dev/hvc0` and stops it at once, as before (tested with a node on `dev` 394b7e9f). So a service must not depend on the device being there: when it is missing, the service runs without notices. A node that knows the field but not the declared path, system or format refuses the service.
2. **A service that declares the notice but never reads `/dev/hvc0` makes the node wait until `<t>` at each stop and each hibernation**, because nothing ends the VM early. If the service does not read the device, do not set `notice`.

A service with no declaration keeps its bytes and its hash, gets no device, and is stopped at once, as before.

---

#### `api`
- **Type:** `array of objects`
- **Required:** No
- **Description:** Declares the API slots (ports) exposed by the service, along with their transport protocol, application protocol stack, and price per method call.

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `port` | int | Yes | Port number the service listens on |
| `transport` | string or array | No | The transport of the port: `tcp` (the default) or `udp`. A name that the node does not know fails the pack |
| `protocol` | array or object | No | The protocol above the transport, in one of the two forms below. If it is absent, the slot says only its transport |
| `protocol_stack` | array of protocol descriptors | No | The protocol layers of the slot, bottom layer first. Each entry has one of the two forms below, as in a network's `protocol_stack`. Use it when some of the layers are not in the catalogue. A slot declares `protocol` or `protocol_stack`, not both |
| `mu_per_call` | object | No | Map of method name → price in MU (integer; the node's unit of account) |

**The two forms of a protocol:**

- **A list of names** of the catalogue, from the bottom layer to the top: `["http2", "grpc"]`.
  Each name is one layer. The packer writes the parts of the file with that
  name in `contract/descriptors/protocols/`. The names are `bee-rpc`, `celaut-chat`,
  `celaut-gateway`, `celaut-observe`, `celaut-succession`, `ergo-p2p`, `ergo-rest`, `grpc`,
  `http2`, `tcp`, `tls`, `tor-onion-v3` and `udp`. A name that is not in the catalogue fails
  the pack, and the error gives the name.
- **An object** with `formal`: one layer, for a protocol that is not in the catalogue (for
  example HTTP/1.1). An object with no `formal` fails the pack. An object with `tags` or
  `prose` also fails the pack: a protocol is its formal only.

A descriptor on the wire is a list of parts, which the packer makes from the formal. A node
compares two protocols by these parts. So a protocol with no formal names nothing.

> **The id of a service changes** if its `service.json` has the list form, or a slot with no
> `protocol` and no `protocol_stack`. Before, the packer wrote one layer with the names as
> tags and no formal, or one empty layer. Now it writes the layers of the catalogue, or no
> layer above the transport. A service whose protocols are objects with a `formal` keeps its
> id.

**Example — Single gRPC slot:**
```json
{
    "api": [
        {
            "port": 50051,
            "transport": "tcp",
            "protocol": ["http2", "grpc"],
            "mu_per_call": {
                "Solve": 100,
                "SolveStream": 200
            }
        }
    ]
}
```

**Example — Multiple slots with different protocols:**
```json
{
    "api": [
        {
            "port": 50051,
            "transport": "tcp",
            "protocol": ["http2", "grpc"]
        },
        {
            "port": 8080,
            "transport": "tcp",
            "protocol": {"formal": {"name": "http1.1", "spec": "RFC 9112"}}
        }
    ]
}
```

**Example — A slot with two protocol layers (HTTP, and a convention above it):**
```json
{
    "api": [
        {
            "port": 8080,
            "transport": "tcp",
            "protocol_stack": [
                {"formal": {"name": "http1.1", "spec": "RFC 9112"}},
                {"formal": {"name": "chatui-chat"}}
            ]
        }
    ]
}
```

---

#### `envs`
- **Type:** `array of strings`, or an object `{name: description}`
- **Required:** No
- **Description:** The environment variables that the service asks for. The list gives only the names. The object also says what each variable is for. A name must not be empty. A description is a string, and it can be empty.

```json
{
    "envs": ["MY_ENV_VAR", "ANOTHER_ENV"]
}
```

```json
{
    "envs": {
        "MY_ENV_VAR": "The token of the API.",
        "ANOTHER_ENV": ""
    }
}
```

> **Note:** The packer writes one `DescriptorKeyValue` for each name into `Service.Container.environment_variables`. Its `value` is the format `any` (`contract/descriptors/environment_formats/any.descriptor`), and its `description` is the text of the object form. A person reads the description: a node does not decide anything from it. `nodo service_envs` shows the names and the descriptions, and `nodo execute` asks for the names. The declaration is part of the service, so it is part of the service id. `service.json` cannot give another format.

At launch the values for these names come from `Configuration.environment_variables`
(`nodo execute -e <key> <value>`). A service that has `config_file: true` always finds them inside `__config__`
(`config.environment_variables`) whether or not it reads the rest of this section —
but a name that also matches the shape `[A-Za-z_][A-Za-z0-9_]*`, is not one of a
short reserved list (`LD_PRELOAD`, `LD_LIBRARY_PATH`, `LD_AUDIT`), and whose value
carries no `NUL` byte and stays under 32 KiB, is *additionally* delivered as a real
Linux environment variable on the entrypoint's own process — so `os.getenv("MY_ENV_VAR")`
works with no protobuf parsing needed. A name that fails that check is never dropped,
it simply is not handed to the process directly; it still lives in `__config__` exactly
as before. See `src/utils/guest_env.py` for the exact rule.

One difference between the two paths: a value's trailing newline(s), if it had any, do
not survive the Linux env var (the guest's `/init` decodes it through shell command
substitution, which strips them). `__config__.config.environment_variables` always
carries the exact bytes; a service that needs a value's trailing whitespace intact
should read it from there instead of from its own environment.

---

#### `network`
- **Type:** `array of objects`
- **Required:** No
- **Description:** Declares the network access requirements of the service.

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `tags` | array of strings | Yes | The names of the destinations, one network for each. An entry with no `tags` raises `KeyError`. These names are input of the packer: `Service.Network` has no tags |
| `formal` | object of string → string | No | The machine-readable ask. The packer puts it in the value of `Service.Network.domain` as the sorted `key=value` body every celaut descriptor uses (`node_identity.component_formal`). Values must be **JSON strings** — a number is refused, not stringified. A value may be the template `"${VAR_NAME}"`, filled in at launch by the instantiator. A `port` key is read by the hostname resolution (#389) as the standard port the name answers on, and refused at pack time if it is not a port number |
| `protocol_stack` | array of protocol descriptors | No | Protocols the peers in this domain must speak. Each entry is a list of names of the catalogue (`["ergo-rest"]`) or an object with `formal`, read by the same parser as an api slot's `protocol`. It says nothing about ports: a peer's port is assigned by the node publishing it, not chosen by a declaration |

##### `tags` — one network for each tag

One network has one domain. So the packer writes one `Service.Network` for each tag of an
entry, with the same `formal` and the same `protocol_stack`:

```json
{
    "network": [
        {
            "tags": ["google.com", "www.google.com"]
        },
        {
            "tags": ["my-domain"]
        }
    ]
}
```

The packer reads the form of the tag to select the kind of the domain: `*` is
`all-addresses`, `pow:<chain>` is `proof-of-work`, a lowercase name with a `.` is
`host-name`, and any other tag is `celaut-instances`. The service holds the formal of the
kind and the name. The node then knows the kind by that formal, never by the form of the name
(see [`NETWORKS.md`](NETWORKS.md)).

##### `formal` — what a network *is*, not just what it is called

A tag names a *class* of communication domain; `formal` says which instance of that
class is meant. `pow:ergo` names the Ergo network — `formal` says *which* Ergo
network: peers whose main chain contains block B and carries at least D cumulative
work. Two services on the same chain asking for different blocks are not in the same
domain, and tags alone cannot express that.

The encoding is the one every other celaut descriptor uses: `key=value` lines,
sorted by key, UTF-8. It is written here from a flat JSON object, so authoring order
never changes the packed bytes — which matters because `formal` is compared **byte
for byte** by `match_networks`.

**Values are strings and only strings.** JSON numbers are refused rather than
converted: a cumulative-difficulty value outgrew an IEEE double long ago, so
accepting `1152921504606846976` unquoted would mean packing a rounded requirement no
peer can satisfy, with nothing in the spec showing where the digits went.

**Unrecognized keys are preserved, not refused.** The vocabulary of a domain belongs
to the domain, not to the packer. A key outside the one the node reads rides along in
the packed bytes, is round-tripped by every reader, and is enforced by none of them —
that is the contract set in [#366](https://github.com/celaut-project/nodo/pull/366).
What *is* refused is a missing required key or a malformed value of one that is
understood: validating what is known is a different thing from rejecting what is not.

**A `pow:` ask is parsed at pack time.** When an entry carries both a `pow:*` tag and
a `formal`, the packer runs it through `src/manager/pow_networks.parse_pow_formal` —
the very function that will read it at launch. A missing `pow.block_id`, a difficulty
that is not a base-10 integer, or a `pow:ergo` tag whose body says
`pow.chain=bitcoin` fails the **pack**, not a node launching the published service.
Nothing contacts a peer: this is validation of the text, not resolution. A `pow:` tag
with no `formal` is left alone — that is the legitimate "any peer on this chain" an
ancestor declares when granting a whole chain (see [`NETWORKS.md`](NETWORKS.md)).

##### `${VAR}` — a key whose value the instantiator writes

A `formal` key that says *which concrete instance of a protocol to join* — mainnet or
testnet, which block, how much work — is a **selection key**, and the decision
belongs to whoever instantiates the service, not to its author. Writing `"${VAR}"` in
place of the value says so:

```json
"formal": {
    "pow.chain": "ergo",
    "pow.consensus": "autolykos-v2",
    "pow.block_id": "${ERGO_BLOCK_ID}",
    "pow.min_cumulative_difficulty": "${ERGO_MIN_CUMULATIVE_DIFFICULTY}"
}
```

At launch the node fills these from the launcher's
`Configuration.environment_variables`. If every one is answered it resolves the
network normally; if any is not, **that network alone is skipped** and omitted from
`__config__`, to be resolved later over `Gateway.ResolveNetwork`. A missing variable
is never an error and never aborts a launch. A variable with a value is fixed for the
instance and its descendants: to let them choose the value later, declare the network
without that key. Full model, including the
`ResolveNetwork` subset rule that bounds what a guest may later ask for:
[`NETWORKS.md` → `${VAR}` templates](NETWORKS.md).

The grammar, enforced here at pack time:

| Rule | |
|---|---|
| `${NAME}` | NAME is `[A-Za-z_][A-Za-z0-9_]*` |
| Whole values only | A value is **entirely** a placeholder or contains none. `"abc${X}"` fails the pack — a `formal` value is compared byte for byte, and half a value can be said neither to be fixed by the author nor left to the instantiator. It applies to every network's `formal`, not only a `pow:` one: the grammar belongs to the field. |
| `pow.chain` | Never templatable. It is an identity key that must agree with the `pow:<chain>` tag the operator's policy vetted. |
| Everything else is still checked | `parse_pow_formal` runs with templates allowed, not with validation off: a templated ask missing `pow.chain`, or with a non-integer literal in another key, still fails the pack. |
| Bytes stay canonical | `component_formal` sorts the keys whether they hold values or placeholders, so authoring order never changes the packed bytes. Pinned by `tests/test_pow_formal_templates.py`. |

**A `formal` with no template packs byte-identically to before this existed** — the
same guarantee an absent `formal` already had, and for the same reason: the spec is
hashed into the service id.

```json
{
    "network": [
        {
            "tags": ["pow:ergo"],
            "formal": {
                "pow.chain": "ergo",
                "pow.block_id": "b0244dfc267baca974a4caee06120321562784303a8a688976ae56170e4d175b",
                "pow.min_cumulative_difficulty": "1152921504606846976",
                "pow.max_tip_age_s": "3600"
            },
            "protocol_stack": [
                ["ergo-p2p"]
            ]
        }
    ]
}
```

> **An entry that declares neither `formal` nor `protocol_stack` packs to exactly the
> bytes it did before this was added.** The spec is hashed into the service id, so an
> empty field written where there was none would give every existing service a new id
> on its next repack, for no change in meaning. Pinned by
> `tests/test_packer_network_formal.py`.

> **Each tag is one network.** `["google.com", "www.google.com"]` makes two networks, one
> for each host, and the node resolves the two. The `service_networks` policy of the
> operator reads the name of each network.
>
> If two destinations need a different `formal` or `protocol_stack`, write two
> entries.
>
> **A tag is a concrete hostname or a label — never a glob.** `*.googlevideo.com`
> fails the pack (#391): the resolver answers names, and no resolver answers a
> wildcard. Declare each host as its own tag, or `*` for open egress and narrow
> inside the service. A name that does not resolve at launch time — a glob in an
> older pack, a typo, a host that is down right now — yields no peers for that
> network: the reason is on the log, and the guest boots
> with default-deny toward that host. It does not fail the launch.
>
> **A hostname tag grants addresses, not name resolution.** The node resolves the
> name itself and opens the resulting IPs on the port the entry's `formal` states as
> `port=<n>` — the standard port the name is expected to answer on, which is the one
> case where a declaration says a port at all: every other peer is an instance
> published on the port the node running it assigned. An entry stating no port opens
> 80 and 443, and no request or descendant can get another port from it; one stating a port this node could
> not honour fails the pack. Nothing is read out of a `protocol_stack` or guessed
> from a tag — `https` is a protocol's name, not 443.
>
> Nothing inside the guest can *look the name up*: no DNS is served and port 53 is
> not opened for it. A program that reads addresses from `__config__` works; a
> program handed a URL (`curl`, `yt-dlp`, any HTTP client) fails at
> `getaddrinfo()` and never reaches the allow. Such a service must declare `"*"`
> today and narrow inside the image. See
> [`NETWORKS.md`](NETWORKS.md#1-hostname-tags) (#389).
>
> ⚠️ **This is the syntax, not the authorization.** What a service *declares*
> here is a request. What it is *granted* is that request intersected with what
> every generation above it declared — the direct father's spec, then its
> father's, up to the topmost local ancestor
> (`filter_networks_with_ancestors`). A father grants a network of the same kind (the
> two formals of the domain are equal by structure) if the value of the child has each
> line of the value of the father. The name does not decide, and `*` is a kind of its
> own: a father declaring `["api.example.com"]` grants a child asking for `["*"]`
> nothing, and a father declaring `["*"]` does not grant `["api.example.com"]`. A
> father declaring no network grants its children nothing at all, whatever they asked for.
>
> **So a service that launches dependencies must declare, for itself, every
> network those dependencies need.** There is no way to pass a domain down
> without also holding it.
>
> Getting this wrong does not fail: the filter returns an empty list,
> `build_network_resolution` raises nothing, and the guest boots with the default
> `block_all` and no allow rules. The instance starts and is reported healthy, and
> reaches nothing — with every symptom in the child and the fix in the parent's
> `service.json`. Full model: [`NETWORKS.md`](NETWORKS.md).

```json
{
    "network": [
        {
            "tags": ["*"]
        },
        {
            "tags": ["my-cluster"]
        }
    ]
}
```

---

### Complete service.json Examples

#### Minimal — Simple service, no API
```json
{
    "tag": "my-worker",
    "architecture": "linux/amd64",
    "init": {
        "entry_path": ["usr", "local", "bin", "worker"]
    }
}
```

#### Standard gRPC service
```json
{
    "tag": "solver-service",
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 104857600,
            "disk_space": 2147483648
        },
        "at_most": {
            "mem_limit": 524288000,
            "disk_space": 10737418240
        }
    },
    "init": {
        "entry_path": ["app", "start.sh"]
    },
    "api": [
        {
            "port": 50051,
            "transport": "tcp",
            "protocol": ["http2", "grpc"],
            "mu_per_call": {
                "Solve": 100
            }
        }
    ]
}
```

#### Full-featured service
```json
{
    "tag": ["ml-inference", "v3"],
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 536870912,
            "disk_space": 10737418240,
            "cpu_period": 100000,
            "cpu_quota": 50000,
            "blkio_weight": 200
        },
        "at_most": {
            "mem_limit": 2147483648,
            "disk_space": 53687091200,
            "cpu_period": 100000,
            "cpu_quota": 200000,
            "blkio_weight": 700
        }
    },
    "init": {
        "entry_path": ["usr", "local", "bin", "serve"]
    },
    "api": [
        {
            "port": 50051,
            "transport": "tcp",
            "protocol": ["http2", "grpc"],
            "mu_per_call": {
                "Predict": 150,
                "BatchPredict": 600
            }
        }
    ],
    "envs": ["MODEL_VERSION", "DATASET_ID"],
    "network": [
        {
            "tags": ["model-registry"]
        }
    ]
}
```

---

## Dockerfile - Complete Reference

The Dockerfile plays a critical role in the service packing process. Unlike a typical Docker deployment where the image is run directly, here **the build is used solely to produce a filesystem snapshot** — the container is never actually run. The packer uses `buildctl build` with `--output type=tar` to export the full filesystem of the built image, which is then parsed, hashed, and stored as the service specification. BuildKit is driven directly rather than through `docker buildx` (which is only a front end for it), because the standalone daemon runs rootless: a local pack therefore needs no privileges at all.

### How the Dockerfile is Used

```
Dockerfile
    │
    ▼
buildctl build
--frontend dockerfile.v0     ← builds the Dockerfile
--opt platform=<arch>        ← from service.json "architecture"
--output type=tar,dest=...   ← exports raw filesystem, not an image
    │
    ▼
filesystem.tar
    │
    ▼
Extracted to: CACHE/<aux_id>/filesystem/
    │
    ▼
Parsed recursively into celaut.Service.Container.Filesystem protobuf
    │
    ├── Small files → embedded directly as bytes
    └── Large files → stored as blocks (referenced by hash)
```

> **Key insight:** The Dockerfile is not used to define a running container — it is used to **construct a filesystem**. Everything that ends up in the image's filesystem will be part of the service specification. The entrypoint, ports, environment variables, and resource limits are all defined in `service.json`, not in the Dockerfile.

---

### What to Put in the Dockerfile

The Dockerfile should:
- Install all runtime dependencies
- Copy the service source code and assets
- Set up the filesystem so the entrypoint defined in `service.json → init.entry_path` is executable and in place

The Dockerfile should **not**:
- Define `CMD` or `ENTRYPOINT` (these are ignored — entrypoint is read from `service.json`)
- Expose ports with `EXPOSE` (ports are defined in `service.json → api`)
- Define `ENV` for runtime configuration (declare variable names with `service.json → envs`)

---

### COPY Path Adjustment

During preparation the `.service/Dockerfile` **always** has its `COPY` paths rewritten (this applies whether the Dockerfile started at the project root or was already in `.service/`). Any `COPY` origin that starts with `.` is adjusted by prefixing it with `service/`:

```dockerfile
# Original Dockerfile (at project root)
COPY ./src /app/src
COPY ./requirements.txt /app/

# After preparation (moved to .service/, paths adjusted)
COPY service/src /app/src
COPY service/requirements.txt /app/
```

This happens because the Docker build context is set to `.service/`, where the `service/` directory contains the packaged project files.

> ⚠️ The rewrite applies to any origin starting with `.` (so `./src` and `.env` — which becomes `serviceenv` — are affected), **except** `--from=` origins in multi-stage builds. Absolute paths and URLs are left unchanged.
>
> ⚠️ A bare relative origin **without** a leading `./` (e.g. `COPY src /app`) is **not** adjusted. Because the build context is `.service/` and the project files live under `service/`, such a path will break the build. Always write project-relative `COPY` origins with a `./` prefix.

---

### Dockerfile Examples

#### Example 1 — Simple Python service
```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY ./requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY ./src /app/src
COPY ./start.sh /app/start.sh

RUN chmod +x /app/start.sh
```

Paired `service.json`:
```json
{
    "tag": "my-python-service",
    "architecture": "linux/amd64",
    "init": {
        "entry_path": ["app", "start.sh"]
    },
    "api": [
        {
            "port": 50051,
            "transport": "tcp",
            "protocol": ["http2", "grpc"]
        }
    ]
}
```

---

#### Example 2 — Multi-stage build to minimize filesystem size
```dockerfile
# Build stage
FROM python:3.11 AS builder
WORKDIR /build
COPY ./requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# Runtime stage — only the final stage's filesystem is exported
FROM python:3.11-slim
WORKDIR /app
COPY --from=builder /install /usr/local
COPY ./src /app/src
COPY ./start.sh /app/start.sh
RUN chmod +x /app/start.sh
```

> **Tip:** Multi-stage builds are highly recommended. Only the **final stage** is exported as the filesystem. Use intermediate stages to compile, install, or build without including build tools in the final service package.

---

#### Example 3 — C/Go compiled binary service
```dockerfile
# Build stage
FROM golang:1.22 AS builder
WORKDIR /src
COPY ./src /src
RUN go build -o /out/myservice ./cmd/myservice

# Minimal runtime image
FROM debian:bookworm-slim
WORKDIR /app
COPY --from=builder /out/myservice /app/myservice
RUN chmod +x /app/myservice
```

Paired `service.json`:
```json
{
    "tag": "my-go-service",
    "architecture": "linux/amd64",
    "init": {
        "entry_path": ["app", "myservice"]
    }
}
```

---

#### Example 4 — Service with internal dependencies already packed into the filesystem
```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY ./requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY ./src /app/src
COPY ./start.sh /app/start.sh

# Include dependency directory inside the filesystem
# (as packed by pack_config.json into __services__)
COPY ./__services__ /app/__services__
COPY ./__metadata__ /app/__metadata__

RUN chmod +x /app/start.sh
```

---

Agrega esta sección al README, después de los ejemplos de Dockerfile existentes:

---

### Dockerfile Examples by Language / Framework

---

#### Java (Spring Boot)

```dockerfile
# Build stage
FROM maven:3.9-eclipse-temurin-21 AS builder
WORKDIR /build
COPY ./pom.xml .
# Download dependencies first (layer caching)
RUN mvn dependency:go-offline -B
COPY ./src ./src
RUN mvn package -DskipTests -B

# Runtime stage
FROM eclipse-temurin:21-jre-jammy
WORKDIR /app
COPY --from=builder /build/target/*.jar /app/app.jar
COPY ./start.sh /app/start.sh
RUN chmod +x /app/start.sh
```

`start.sh`:
```bash
#!/bin/sh
exec java \
  -XX:+UseContainerSupport \
  -XX:MaxRAMPercentage=75.0 \
  -jar /app/app.jar
```

`service.json`:
```json
{
    "tag": "my-spring-service",
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 268435456,
            "disk_space": 2147483648,
            "cpu_period": 100000,
            "cpu_quota": 50000
        },
        "at_most": {
            "mem_limit": 1073741824,
            "disk_space": 5368709120,
            "cpu_period": 100000,
            "cpu_quota": 200000
        }
    },
    "init": {
        "entry_path": ["app", "start.sh"]
    },
    "api": [
        {
            "port": 8080,
            "transport": "tcp",
            "protocol": {"formal": {"name": "http1.1", "spec": "RFC 9112"}},
            "mu_per_call": {
                "POST /solve": 100,
                "GET /status": 10
            }
        }
    ]
}
```

`pack_config.json`:
```json
{
    "include": [
        "src",
        "pom.xml",
        "start.sh",
        ".service/pack_config.json"
    ],
    "ignore": [
        "target/",
        "*.md",
        ".mvn/",
        "**/*.class"
    ]
}
```

> **Note:** The JAR is assembled inside the Docker build stage — you do **not** need to include compiled artifacts in `pack_config.json`. Only source files and the startup script are needed.

---

#### Java (Gradle)

```dockerfile
# Build stage
FROM gradle:8.7-jdk21 AS builder
WORKDIR /build
# Copy only gradle files first for dependency caching
COPY ./build.gradle.kts ./settings.gradle.kts ./
COPY ./gradle ./gradle
RUN gradle dependencies --no-daemon
COPY ./src ./src
RUN gradle bootJar --no-daemon

# Runtime stage
FROM eclipse-temurin:21-jre-jammy
WORKDIR /app
COPY --from=builder /build/build/libs/*.jar /app/app.jar
COPY ./start.sh /app/start.sh
RUN chmod +x /app/start.sh
```

`pack_config.json`:
```json
{
    "include": [
        "src",
        "build.gradle.kts",
        "settings.gradle.kts",
        "gradle",
        "start.sh",
        ".service/pack_config.json"
    ],
    "ignore": [
        "build/",
        ".gradle/",
        "*.md"
    ]
}
```

---

#### PHP / Laravel

```dockerfile
# Build stage — install Composer dependencies
FROM composer:2.7 AS composer
WORKDIR /app
COPY ./composer.json ./composer.lock ./
RUN composer install \
    --no-dev \
    --no-scripts \
    --no-autoloader \
    --prefer-dist \
    --ignore-platform-reqs
COPY ./src ./src
RUN composer dump-autoload --optimize --no-dev

# Runtime stage
FROM php:8.3-fpm-alpine

# Install required PHP extensions
RUN apk add --no-cache \
        libpng-dev \
        libjpeg-turbo-dev \
        libwebp-dev \
        oniguruma-dev \
        libxml2-dev \
        zip \
        unzip \
    && docker-php-ext-install \
        pdo \
        pdo_mysql \
        mbstring \
        xml \
        pcntl \
        bcmath

WORKDIR /var/www

# Copy app source
COPY --from=composer /app/vendor ./vendor
COPY ./src /var/www
COPY ./start.sh /var/www/start.sh

RUN chmod +x /var/www/start.sh \
    && chown -R www-data:www-data /var/www/storage \
    && chown -R www-data:www-data /var/www/bootstrap/cache
```

`start.sh`:
```bash
#!/bin/sh
set -e

# Run Laravel migrations on startup
php /var/www/artisan migrate --force

# Start PHP-FPM
exec php-fpm
```

`service.json`:
```json
{
    "tag": "my-laravel-service",
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 134217728,
            "disk_space": 2147483648
        },
        "at_most": {
            "mem_limit": 536870912,
            "disk_space": 10737418240
        }
    },
    "init": {
        "entry_path": ["var", "www", "start.sh"]
    },
    "api": [
        {
            "port": 9000,
            "transport": "tcp",
            "protocol": {"formal": {"name": "fastcgi", "spec": "FastCGI Specification 1.0"}},
            "mu_per_call": {
                "request": 50
            }
        }
    ]
}
```

`pack_config.json`:
```json
{
    "include": [
        "src",
        "composer.json",
        "composer.lock",
        "start.sh",
        ".service/pack_config.json"
    ],
    "ignore": [
        "vendor/",
        "node_modules/",
        "tests/",
        "*.md",
        ".env",
        ".env.*",
        "storage/logs/*",
        "storage/framework/cache/*"
    ]
}
```

> **Important:** Never include `.env` files in the package. Laravel environment configuration should be injected at runtime via the service configuration mechanism (declare variable names with `service.json → envs`).

---

#### Rust

```dockerfile
# Build stage
FROM rust:1.78-slim AS builder
WORKDIR /build

# Install build dependencies
RUN apt-get update && apt-get install -y \
    pkg-config \
    libssl-dev \
    && rm -rf /var/lib/apt/lists/*

# Cache dependencies by building only the dependency graph first
COPY ./Cargo.toml ./Cargo.lock ./
RUN mkdir src && echo "fn main() {}" > src/main.rs
RUN cargo build --release
RUN rm -rf src

# Build actual source
COPY ./src ./src
# Touch main.rs to force rebuild
RUN touch src/main.rs
RUN cargo build --release

# Runtime stage — minimal image
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y \
    libssl3 \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /build/target/release/myservice /app/myservice
COPY ./start.sh /app/start.sh
RUN chmod +x /app/myservice /app/start.sh
```

`start.sh`:
```bash
#!/bin/sh
exec /app/myservice
```

`service.json`:
```json
{
    "tag": "my-rust-service",
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 33554432,
            "disk_space": 536870912,
            "cpu_period": 100000,
            "cpu_quota": 50000
        },
        "at_most": {
            "mem_limit": 268435456,
            "disk_space": 2147483648,
            "cpu_period": 100000,
            "cpu_quota": 400000
        }
    },
    "init": {
        "entry_path": ["app", "start.sh"]
    },
    "api": [
        {
            "port": 50051,
            "transport": "tcp",
            "protocol": ["http2", "grpc"],
            "mu_per_call": {
                "Process": 75,
                "ProcessStream": 150
            }
        }
    ]
}
```

`pack_config.json`:
```json
{
    "include": [
        "src",
        "Cargo.toml",
        "Cargo.lock",
        "start.sh",
        ".service/pack_config.json"
    ],
    "ignore": [
        "target/",
        "tests/",
        "benches/",
        "*.md",
        ".env"
    ]
}
```

> **Tip:** The Rust binary produced in the build stage is fully self-contained (statically linked against musl libc if you use `rust:alpine` as the builder). For even smaller images, use `FROM scratch` as the runtime stage if your binary is fully static:
>
> ```dockerfile
> FROM rust:1.78-alpine AS builder
> RUN apk add --no-cache musl-dev
> WORKDIR /build
> COPY ./Cargo.toml ./Cargo.lock ./
> RUN mkdir src && echo "fn main() {}" > src/main.rs
> RUN cargo build --release --target x86_64-unknown-linux-musl
> RUN rm -rf src
> COPY ./src ./src
> RUN touch src/main.rs
> RUN cargo build --release --target x86_64-unknown-linux-musl
>
> # Completely empty filesystem — only your binary
> FROM scratch
> COPY --from=builder /build/target/x86_64-unknown-linux-musl/release/myservice /myservice
> ```
>
> `service.json` entry_path in this case:
> ```json
> { "init": { "entry_path": ["myservice"] } }
> ```

---

#### Node.js (Express / generic)

```dockerfile
# Build stage — install and prune dependencies
FROM node:22-alpine AS builder
WORKDIR /build
COPY ./package.json ./package-lock.json ./
RUN npm ci --omit=dev

# Runtime stage
FROM node:22-alpine
WORKDIR /app

# Copy pruned node_modules from builder
COPY --from=builder /build/node_modules ./node_modules

# Copy application source
COPY ./src ./src
COPY ./package.json ./
COPY ./start.sh ./start.sh

RUN chmod +x /app/start.sh
```

`start.sh`:
```bash
#!/bin/sh
exec node /app/src/index.js
```

`service.json`:
```json
{
    "tag": "my-node-service",
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 134217728,
            "disk_space": 1073741824
        },
        "at_most": {
            "mem_limit": 536870912,
            "disk_space": 5368709120
        }
    },
    "init": {
        "entry_path": ["app", "start.sh"]
    },
    "api": [
        {
            "port": 3000,
            "transport": "tcp",
            "protocol": {"formal": {"name": "http1.1", "spec": "RFC 9112"}},
            "mu_per_call": {
                "POST /process": 80,
                "GET /health": 5
            }
        }
    ]
}
```

`pack_config.json`:
```json
{
    "include": [
        "src",
        "package.json",
        "package-lock.json",
        "start.sh",
        ".service/pack_config.json"
    ],
    "ignore": [
        "node_modules/",
        "tests/",
        "**/*.test.js",
        "**/*.spec.js",
        "*.md",
        ".env",
        ".env.*",
        "coverage/"
    ]
}
```

---

#### Node.js (TypeScript)

```dockerfile
# Build stage — compile TypeScript
FROM node:22-alpine AS builder
WORKDIR /build
COPY ./package.json ./package-lock.json ./tsconfig.json ./
RUN npm ci
COPY ./src ./src
RUN npm run build

# Dependency stage — production only
FROM node:22-alpine AS deps
WORKDIR /deps
COPY ./package.json ./package-lock.json ./
RUN npm ci --omit=dev

# Runtime stage
FROM node:22-alpine
WORKDIR /app
COPY --from=deps /deps/node_modules ./node_modules
COPY --from=builder /build/dist ./dist
COPY ./package.json ./
COPY ./start.sh ./start.sh
RUN chmod +x /app/start.sh
```

`start.sh`:
```bash
#!/bin/sh
exec node /app/dist/index.js
```

`service.json`:
```json
{
    "tag": "my-ts-service",
    "architecture": "linux/amd64",
    "resources": {
        "at_init": {
            "mem_limit": 134217728,
            "disk_space": 1073741824
        },
        "at_most": {
            "mem_limit": 536870912,
            "disk_space": 5368709120
        }
    },
    "init": {
        "entry_path": ["app", "start.sh"]
    },
    "api": [
        {
            "port": 3000,
            "transport": "tcp",
            "protocol": {"formal": {"name": "http1.1", "spec": "RFC 9112"}}
        }
    ]
}
```

`pack_config.json`:
```json
{
    "include": [
        "src",
        "package.json",
        "package-lock.json",
        "tsconfig.json",
        "start.sh",
        ".service/pack_config.json"
    ],
    "ignore": [
        "node_modules/",
        "dist/",
        "**/*.test.ts",
        "**/*.spec.ts",
        "*.md",
        ".env",
        "coverage/"
    ]
}
```

> **Note:** The compiled `dist/` output lives only inside the Docker build stage. There is no need to include it in `pack_config.json` — it is never part of the source package, only of the final exported filesystem.

---

### Resource Reference by Language

The following table provides a starting point for resource configuration based on typical language runtime overhead. Adjust values based on your actual workload.

| Language / Runtime | Typical `at_init` mem | Typical `at_most` mem | Notes |
|--------------------|-----------------------|-----------------------|-------|
| Python | 30–80 MB | 200–500 MB | Depends heavily on loaded libraries |
| Java (JVM) | 200–400 MB | 512 MB–2 GB | Use `-XX:+UseContainerSupport` |
| PHP-FPM | 64–128 MB | 256–512 MB | Per worker process |
| Rust (native) | 4–32 MB | 64–256 MB | Extremely low baseline |
| Node.js | 64–128 MB | 256–512 MB | V8 heap overhead |
| Go | 16–64 MB | 128–512 MB | Low baseline, GC dependent |

---

### Filesystem Parsing Behaviour

Once the Docker build produces the filesystem tar, the packer recursively parses every file and directory according to these rules:

| Entry type | Behaviour |
|------------|-----------|
| Regular file (small) | Embedded directly as raw bytes in the protobuf |
| Regular file (large, ≥ `MIN_BUFFER_BLOCK_SIZE`) | Stored as a separate content-addressed block; referenced by hash |
| Directory | Recursively parsed |
| Symlink | Stored with source and destination paths |
| Device node (block/char) | Stored as a file placeholder; recovered via the `entry_metadata` keys during build |
| Whiteout file (`.wh..wh..opq`) | Skipped (OCI layer opaque whiteout marker) |

> **Block storage:** Large files are stored as blocks identified by their content hash. This deduplicates identical large files across services and avoids embedding huge blobs directly in the protobuf. `GetService` also skips re-sending a block the requesting peer already holds: the peer tells the sender mid-transfer, over the same call, so the saving reaches the wire and not only the disk (issue #371). The same holds for the Service that a `StartService` or `GetServiceEstimatedCost` request carries: the node that receives it says which blocks it holds, and a sender that asked for it (`block_skip`) stops sending them. A sender that did not ask sends all of them, as before.

---

### Dockerfile Best Practices for This Packer

1. **Always use multi-stage builds** to keep the exported filesystem minimal
2. **`CMD`, `ENTRYPOINT`, and `EXPOSE` are ignored** — the entrypoint comes from `service.json → init.entry_path`, and ports from `service.json → api`
3. **Make your entrypoint script executable** (`chmod +x`) inside the Dockerfile, since file permissions are preserved in the exported filesystem
4. **Minimize the number of layers** in the final stage to keep the filesystem clean
5. **Use slim or minimal base images** (`-slim`, `alpine`, `distroless`) to reduce the final package size
6. **Do not include build tools in the final stage** — use multi-stage builds to compile and then copy only the artifacts
7. **Avoid writing to `/tmp` at build time** if those files are not needed at runtime — they will be included in the exported filesystem

---

## Service Preparation Process

### 1. Directory Preparation (`prepare_directory`)

```
Input: local directory or Git repo URL
           │
           ▼
   Create cache directory
   with unique identifier
           │
           ▼
   Does .service/ exist?
      │           │
     Yes          No
      │           │
      │    Create .service/
      │    Copy Dockerfile,
      │    service.json
      │    (.dockerignore is NOT copied)
      │    Create default pack_config.json
      │           │
      └─────┬─────┘
            │
            ▼
   Read .dockerignore and merge its
   patterns into pack_config.json ignore
   list (the file itself is never copied,
   so Docker never sees it)
            │
            ▼
   Adjust Dockerfile COPY commands
   (./relative → service/relative)
```

### 2. Service ZIP Generation (`generate_service_zip`)

```
project_directory/
        │
        ▼
Clean previous artifacts
(.service.zip, service/)
        │
        ▼
Read pack_config.json
        │
        ├── include defined? ──Yes──► Copy only listed files to service/
        └── No ──────────────────────► Copy all files (except .service/) to service/
        │
        ▼
Apply ignore patterns
        │
        ▼
Export dependencies:
  ├── Copy service deps  → service/__services__/
  │     └── strip wbp.bin if ignore_loadable_protobuf: true
  ├── Copy metadata      → service/__metadata__/
  ├── Copy blocks        → service/__block__/
  └── Write .dependencies if dependencies_env: true
        │
        ▼
zip: true? ──Yes──► Compress __services__, __metadata__, __block__
        │           into services.zip and remove originals
        No
        │
        ▼
Create final .service.zip (zip of entire .service/ directory)
        │
        ▼
Remove temp service/ directory
        │
        ▼
Return path: .service/.service.zip
```

### 3. Packing Process

Once the `.service.zip` is received, the packer extracts it and begins a multi-stage process to convert the service source into a fully specified, content-addressed service artifact.

```
.service.zip
        │
        ▼
┌─────────────────────────────┐
│       EXTRACTION            │
│                             │
│  Unzip to isolated          │
│  temporary directory        │
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│     VALIDATION              │
│                             │
│  Read service.json          │
│  Validate architecture      │
│  field against supported    │
│  platform list              │
│                             │
│  Verify host machine arch   │
│  matches target arch        │
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│     BUILDKIT BUILD          │
│                             │
│  buildctl build             │
│  --opt platform=<arch>      │
│  --output type=tar          │
│                             │
│  Streams build logs         │
│  in real time               │
│                             │
│  On failure → abort with    │
│  full build log             │
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│   FILESYSTEM EXPORT         │
│                             │
│  Extract filesystem.tar     │
│  to temporary directory     │
│                             │
│  Measure total size of      │
│  exported files to          │
│  calculate RAM budget       │
│  for the next stage         │
└────────────┬────────────────┘
             │
             ▼
┌──────────────────────────────────────────────────┐
│              FILESYSTEM PARSING                  │
│                                                  │
│  Traverse every entry recursively:               │
│                                                  │
│  ┌─────────────────────────────────────────┐     │
│  │ For each entry:                         │     │
│  │                                         │     │
│  │  Symlink?  ──► store src + dst paths    │     │
│  │                                         │     │
│  │  Device?   ──► store as placeholder,    │     │
│  │                recover via metadata     │     │
│  │                                         │     │
│  │  Small     ──► embed raw bytes          │     │
│  │  file?         directly in spec         │     │
│  │                                         │     │
│  │  Large     ──► write to content-        │     │
│  │  file?         addressed block,         │     │
│  │                store reference hash     │     │
│  │                                         │     │
│  │  Directory ──► recurse                  │     │
│  │                                         │     │
│  │  Whiteout  ──► skip                     │     │
│  │  marker?                                │     │
│  └─────────────────────────────────────────┘     │
│                                                  │
│  File permissions and metadata preserved         │
│  via entry_metadata keys (xattrs) on each entry  │
└────────────┬─────────────────────────────────────┘
             │
             ▼
┌──────────────────────────────────────────────────┐
│            METADATA PARSING                      │
│                                                  │
│  From service.json:                              │
│                                                  │
│  Resources                                       │
│  ├── at_init: mem, disk, cpu, blkio              │
│  └── at_most: mem, disk, cpu, blkio              │
│      (clamped to be ≥ at_init values)            │
│                                                  │
│  Entrypoint                                      │
│  └── entry_path segments + xattrs               │
│                                                  │
│  Config declaration path                         │
│                                                  │
│  Architecture                                    │
│                                                  │
│  API slots                                       │
│  ├── port + transport protocol                   │
│  ├── application protocol stack                  │
│  └── price per method                            │
│                                                  │
│  Environment variables                           │
│  └── envs: name, format "any", description     │
│                                                  │
│  Network requirements                            │
│  └── tags + formal + protocol_stack              │
│      per network entry                           │
└────────────┬─────────────────────────────────────┘
             │
             ▼
┌──────────────────────────────────────────────────┐
│         SERVICE SPECIFICATION STRUCTURE          │
│                                                  │
│  Service                                         │
│  ├── container                                   │
│  │   ├── architecture                            │
│  │   │   └── parts                             │
│  │   │                                           │
│  │   ├── filesystem  ◄── parsed from Docker      │
│  │   │   └── branch[]                            │
│  │   │       ├── name                            │
│  │   │       ├── xattrs (permissions, metadata)  │
│  │   │       └── item (oneof):                   │
│  │   │           ├── file (bytes / block ref)    │
│  │   │           ├── link (src + dst)            │
│  │   │           └── filesystem (recurse)        │
│  │   │                                           │
│  │   ├── init                                    │
│  │   │   ├── entry_path[]                        │
│  │   │   └── xattrs                              │
│  │   │                                           │
│  │   └── resources                               │
│  │       ├── at_init (mem, disk, cpu, blkio)     │
│  │       └── at_most (mem, disk, cpu, blkio)     │
│  │                                               │
│  ├── api                                         │
│  │   │                                           │
│  │   │                                           │
│  │   │                                           │
│  │   └── slot[]                                  │
│  │       ├── port                                │
│  │       ├── protocol (tree of Layer)            │
│  │       │   └── Descriptor { parts[] }          │
│  │       │                                       │
│  │       └── mu_per_call{}                       │
│  │           └── method → GasAmount              │
│  │                                               │
│  └── network[]                                   │
│      ├── domain                                  │
│      └── protocol                                │
└────────────┬─────────────────────────────────────┘
             │
             ▼
┌──────────────────────────────────────────────────┐
│              HASHING & STORAGE                   │
│                                                  │
│  Serialize Service specification                 │
│                                                  │
│  Service id: save() ALWAYS builds a              │
│  multiblock directory and streams all            │
│  blocks to compute the hash (no shortcut).       │
│                                                  │
│  The Case A / Case B split below applies         │
│  only to the *filesystem* HashTag, not the       │
│  service id:                                     │
│  ├── Case A — no large file blocks:              │
│  │   └── hash the raw filesystem bytes           │
│  └── Case B — contains large file blocks:        │
│      └── hash the reconstructed multiblock       │
│          directory contents                      │
│                                                  │
│  Metadata                                        │
│  ├── hashtag                                     │
│  │   ├── hash[]                                  │
│  │   │   ├── Configured algo (e.g. BLAKE3)       │
│  │   │   └── SHA3-256 (universal fallback)       │
│  │   ├── tag[]  ◄── from service.json "tag"      │
│  │   └── attr_hashtag[]                          │
│  │       └── key=1 (container attr)              │
│  │           └── key=2 (filesystem hash)         │
│  │                                               │
│  Validate no duplicate hash types in metadata    │
└────────────┬─────────────────────────────────────┘
             │
             ▼
┌─────────────────────────────┐
│        CLEANUP              │
│                             │
│  Remove temporary build     │
│  and extraction directories │
└────────────┬────────────────┘
             │
             ▼

     (service_id, metadata, service_directory)
```

---

#### Stage Details

**Extraction**
The zip is unpacked into an isolated temporary directory unique to this packing job (named with a `uuid4`), preventing collisions between concurrent packing processes.

The unpacking uses Python's standard-library `zipfile`, not an external `unzip` — that binary is a separate package on Debian and Ubuntu (the `zip` package does not provide it) and is deliberately not among nodo's host dependencies. Four properties are guaranteed:

- **Failures are loud.** A corrupt archive, an unreadable member or a CRC mismatch raises an error naming both the archive and the member. It is not possible for a pack to proceed against an empty or partial directory and fail later with a confusing "missing `service.json`".
- **The input survives a failure.** The `.service.zip` is deleted only after every member has been written successfully. If the unpack fails, the archive is left on disk and only the half-written destination is cleaned up, so the failure can be diagnosed.
- **Permission bits are preserved.** The Unix mode in each member's `external_attr` is restored, so a `chmod +x` entrypoint is still executable when BuildKit receives the build context.
- **Members cannot escape the destination.** Any member resolving outside the unpack directory (`../…`, an absolute path) is refused, as is any symlink member — `generate_service_zip` dereferences, so a link means the archive was not produced by nodo's packer client.

**Validation**
The `architecture` field from `service.json` is matched against the list of supported platforms. If no match is found, or if the host machine's architecture does not match the target, the process is aborted immediately before any build is attempted.

**BuildKit Build**
The build is executed with `buildctl` against nodo's own rootless BuildKit builder, which nodo starts around the pack with the host network. The output is not a container image — it is a raw filesystem tar archive. Build logs are streamed line by line in real time. If the build fails for any reason, the full log output is captured and returned as the error message.

**Filesystem Export**
The tar archive is extracted to a local directory. The total size of all exported files is measured at this point and used to calculate how much RAM to reserve for the parsing stage, based on a configurable memory size factor.

**Filesystem Parsing**
Every file, directory, symlink, and device node in the exported filesystem is traversed recursively. File permissions and ownership metadata are captured and stored as extended attributes on each entry. Files below a configured size threshold are embedded directly as raw bytes in the service specification. Files above that threshold are written to separate content-addressed blocks stored on disk, with only a reference hash kept in the specification. This deduplicates large identical files across services and keeps the specification itself compact.

**Metadata Parsing**
All runtime configuration declared in `service.json` is read and embedded into the service specification: resource limits, entrypoint path, config file location, architecture, API slots with their transport and protocol layers, prices per method, environment-variable names (declared via `envs`, each with the format `any` and its description), and network access requirements with their `formal` body and `protocol_stack` descriptors.

**Service Spec., Hashing & Storage**
The service identifier is generated by hashing the fully serialized Service definition—including container specification, API, and network requirements—where filesystem hashing incorporates either the raw filesystem bytes or the reconstructed multiblock directory contents, after which the resulting digests, tags, and nested filesystem hash are stored in a HashTag tree structure with duplicate-hash-type validation enforced before finalization.

**Cleanup**
All temporary directories created during extraction, building, and filesystem export are removed. Only the final service directory and metadata are returned to the caller.


## Best Practices

### File Organization
- Keep all configuration in `.service/`
- Use `include` for explicit control over packaged files
- Keep root directory clean

### Dockerfile
- Always use multi-stage builds
- `CMD`, `ENTRYPOINT`, and `EXPOSE` are ignored — the entrypoint comes from `service.json → init.entry_path`
- Use minimal base images for the final stage
- Ensure entrypoint scripts are executable inside the Dockerfile

### service.json
- Always specify `architecture` explicitly
- Set realistic `at_init` and `at_most` resource values
- Use `init.entry_path` (not the legacy `entrypoint` field)
- Define all API slots accurately, including per-call prices

### Dependencies
- Use dictionary format for `dependencies` when `dependencies_env: true`
- Use `ignore_loadable_protobuf: true` when protobuf binaries are not needed
- Use `zip: true` for large dependency trees

### Build Size Optimization

| Strategy | Configuration |
|----------|--------------|
| Multi-stage Dockerfile | Separate build and runtime stages |
| Explicit include list | `"include": ["src", "start.sh"]` |
| Exclude test files | `"ignore": ["tests/"]` |
| Zip dependencies | `"zip": true` |
| Strip protobuf | `"ignore_loadable_protobuf": true` |
| Minimal base image | Use `FROM python:3.11-slim` instead of `FROM python:3.11` |

---

## Common Issues and Solutions

### 1. Unsupported Architecture
**Symptom:** `Can't pack this service, not supported architecture.`

**Solution:** Ensure `architecture` in `service.json` is a supported value and matches the host machine architecture.

```json
// ✅ Correct
{ "architecture": "linux/amd64" }
```

---

### 2. Docker Build Failure
**Symptom:** `Critical build error: Command [...] returned non-zero exit status`

**Solutions:**
- Check COPY paths in Dockerfile — if the Dockerfile was moved to `.service/`, relative paths must use `service/` prefix (this is done automatically, but verify)
- Ensure base images are available and accessible
- Check that all files referenced in COPY instructions are present in the `include` list of `pack_config.json`

---

### 3. Missing Entrypoint File in Filesystem
**Symptom:** Service starts but the entrypoint binary/script is not found.

**Solutions:**
- Verify the script is copied in the Dockerfile and marked as executable:
  ```dockerfile
  COPY ./start.sh /app/start.sh
  RUN chmod +x /app/start.sh
  ```
- Verify `init.entry_path` in `service.json` matches the actual path in the container:
  ```json
  { "init": { "entry_path": ["app", "start.sh"] } }
  ```

---

### 4. `dependencies_env` with Array Format
**Symptom:** `Without keys, write env doesn't have sense` exception.

```json
// ❌ Wrong
{ "dependencies": ["dep/path"], "dependencies_env": true }

// ✅ Correct
{ "dependencies": { "MY_DEP": "dep/path" }, "dependencies_env": true }
```

---

### 5. Files Missing from Package
**Symptom:** The final `.service.zip` is missing expected files.

**Solutions:**
- If using `include`, ensure all required files are listed
- Check `ignore` patterns are not too broad
- Verify `.dockerignore` patterns are not accidentally merged into `pack_config.json ignore`

---

### 6. Package Too Large
**Symptom:** The generated `.service.zip` or service is unexpectedly large.

```json
{
    "zip": true,
    "ignore_loadable_protobuf": true,
    "include": ["src", "start.sh"],
    "ignore": ["tests/", "*.pyc", "__pycache__/", "*.md"]
}
```

Also review the Dockerfile:
```dockerfile
# Use multi-stage to avoid including build tools
FROM python:3.11 AS builder
RUN pip install --prefix=/install -r requirements.txt

FROM python:3.11-slim
COPY --from=builder /install /usr/local
COPY ./src /app/src
```

---

### 7. Blocks Not Found
**Symptom:** Blocks are missing from the final package.

**Cause:** Blocks are resolved from each dependency's `_.json` manifest.

**Solution:** Ensure each dependency in the registry has a valid `_.json` file:
```json
[
    ["block-abc123", "some-metadata"],
    ["block-def456", "other-metadata"]
]
```
