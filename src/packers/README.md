# service.json
## Structure

```json
{
  "architecture": "linux/amd64",
  "read_only_filesystem": true,
  "init": {
    "entry_path": ["service", "start"]
  },
  "config_file": true,
  "api": [
    {
      "port": 8080,
      "transport": ["tcp"],
      "protocol": ["http2", "grpc"],
      "mu_per_call": {
        "health": "1",
        "infer": "50"
      }
    }
  ],
  "resources": {
    "at_init": {
      "mem_limit": 10000000,
      "disk_space": 2000000000
    },
    "at_most": {
      "mem_limit": 50000000,
      "disk_space": 4000000000
    }
  },
  "initial_environment_workload": [
    {
      "any_of": [
        {
          "workloads": [
            {
              "count": 1,
              "dependency": {
                "hash": ["0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"],
                "service": {
                  "container": {
                    "resources": {
                      "at_init": { "mem_limit": 1000000000 },
                      "at_most": { "mem_limit": 2000000000 }
                    }
                  }
                }
              }
            }
          ]
        }
      ]
    }
  ],
  "possible_environment_workload": [
    {
      "any_of": [
        {
          "workloads": [
            {
              "count": 1,
              "dependency": {
                "service": {
                  "container": {
                    "resources": {
                      "at_init": { "mem_limit": 40000000000 },
                      "at_most": { "mem_limit": 48000000000 }
                    }
                  }
                }
              }
            }
          ]
        },
        {
          "workloads": [
            {
              "count": 4,
              "dependency": {
                "service": {
                  "container": { "resources": { "at_most": { "mem_limit": 16000000000 } } }
                }
              }
            }
          ]
        }
      ]
    }
  ],
  "network": [
    {
      "tags": ["example.com"],
      "prose": "Outbound access to example.com APIs."
    }
  ],
  "envs": ["API_KEY"]
}
```

## Notes

- `init.entry_path` is serialized to `container.init.entry_path`.
- Legacy `entrypoint` is still accepted in `service.json` and is mapped to `container.init.entry_path`.
- If `service.json` provides slash-based input (for example `"/service/start"`), packer normalizes it to segmented form (`["service","start"]`).
- `init.xattrs` was removed (#670): the node never read it. The packer refuses a `service.json` that has it.
- Every `service.json` object that becomes a key/value list on the wire (`api[].mu_per_call`, `resources.*.benchmark`, and the same fields inside embedded
  services / workload groups) keeps its **object syntax**. The packer writes the list
  sorted by key, so the order keys are typed in never changes the service id, and a key
  written twice in one object is a packing error (JSON alone would silently keep the last).
  See [`protos/README.md`](../../protos/README.md).
- `read_only_filesystem` (boolean, optional, default `false`) is serialized to
  the `read_mode` policy (value `ro`, `formal` in `contract/descriptors/policies/filesystem_root/read_mode.descriptor`) in
  `container.filesystem.policies` — the policy list on the **filesystem itself**, not on
  one of its entries, and only on the root tree that
  `container.filesystem` points at. A nested `Filesystem` (a subdirectory, reached via
  `ItemBranch.item.filesystem`) is not separately mounted, so nothing is written there.
  It declares that the service needs nothing writable beyond `/tmp` and `/run`, which
  are tmpfs; the node then builds it as an immutable erofs/squashfs image instead of a
  pre-sized ext4, and the instance is billed for that image. `at_init.disk_space` stays a ceiling. Which
  of the two formats is used is the node's own choice and is deliberately not
  expressible here. See `docs/PACKING.md` for the full contract.
  - **Absent and `false` are identical**: no `read_mode` policy is written, rather than
    `"rw"`. Absent already means `rw` to every reader, and the tree is hashed into the
    service id, so writing the default would change the id of every existing service on
    its next repack.
  - The value must be a JSON boolean. `"true"` as a string is a packer error naming the
    field, raised when `service.json` is read and before the image is built — coercing
    it would mean treating `"false"` as truthy too.
  - **Refused with `read_only_filesystem: true`:** exporting a shared filesystem (a
    directory whose `branch.policies` carry a `share` policy with `role=shared`). A share is seeded from the
    exporter's own image with `debugfs`, an ext4 reader that cannot open an
    erofs/squashfs image. Importing one (`role=guest`) is fine. The packer refuses this
    at pack time, the same condition the node checks at launch.
  - **Per-entry metadata** (the contract below) is mandatory for `ro`. This packer
    already emits every key on every branch for every service, so there is nothing
    extra to declare; it is asserted before the policy is set.
- `config_file: true` writes the setting `policies/container_init/config-file`, with the value `/__config__`, in `container.init.policies`. No key, or `false`, writes no setting. The key `config_declaration` was removed: the packer ignores it.
- `api[].transport` is `tcp` (the default) or `udp`. It gives the root of the layers of `api.slot[].protocol`, with the formal of its file. A name that the node does not know is an error.
- `api[].protocol` gives the layers of `api.slot[].protocol` above the transport. A list of names gives one layer for each name, from the bottom to the top, with the formal of its file in `contract/descriptors/protocols/`. A name that is not there is an error. For another protocol, use an object with `formal` (and optionally `tags` and `prose`). The same parser reads `network[].protocol_stack`.
- `api[].mu_per_call` is serialized to `api.slot[].mu_per_call` (amounts in MU, the node's unit of account).
- `network[].formal` is a flat object of **string** key/value pairs, serialized to
  `Service.Network.formal` as the sorted `key=value` body (`node_identity.component_formal`).
  Non-string values are refused, not stringified. When the entry also carries a `pow:*` tag,
  the body is run through `src/manager/pow_networks.parse_pow_formal` at pack time, so a
  malformed ask fails here instead of at launch; keys outside the `pow.` vocabulary are
  preserved, not refused. `network[].protocol_stack[]` entries have the two forms
  of `api[].protocol`. Absent, both serialize exactly as before — the spec is hashed into the
  service id. See `docs/PACKING.md` and `docs/NETWORKS.md`.
- `resources.start_time_ms` no longer exists.
- `resources.at_init.benchmark` (object, optional) is serialized to
  `Sysresources.benchmark`: the minimum **per-core, per-second** throughput the service
  requires on named primitives, e.g. `"benchmark": { "int_ops_per_sec": 500000 }`.
  Recognised keys are `BENCHMARK_KEYS` in `src/utils/benchmark.py` (`int_ops_per_sec`,
  `flt_ops_per_sec`, `sha256_hashes_per_sec`, and one memory-bandwidth key per working
  set: `mem_bandwidth_64mib_bytes_per_sec`, `…_256mib_…`, `…_1gib_…`; any other size
  as `mem_bandwidth_<n><kib|mib|gib>_bytes_per_sec` is refused by a node that did not measure
  that size). An
  omitted key is no requirement; values must be non-negative JSON integers, anything else
  is a packer error raised before the image is built. An unrecognised key is kept and
  logged, not refused. `resources.at_most.benchmark` has no meaning and is refused, as are
  the old name `min_benchmark` and the old keys `mem_bandwidth_bytes_per_sec` and
  `mem_bandwidth_working_set_bytes`. Absent, nothing is written and the service id is
  unchanged. Admission enforces it per architecture against the node's measured scores;
  see `docs/PACKING.md`.
- `initial_environment_workload[]` and `possible_environment_workload[]` declare the
  **descendant workloads** of the service: the instances that it starts. They are serialized
  directly to the `Service` fields of the same names, outside `Service.Container`. Both use
  one shape, in conjunctive normal form: a list of **clauses** (AND), each clause
  `{"any_of": [group, ...]}` (OR: one group is enough, the service chooses at run time), each
  group `{"workloads": [workload, ...]}` (AND: the workloads run at the same time), and each
  workload `{"count": n, "dependency": {...}}` (`count` concurrent instances of the
  dependency). A workload has no `resources` field: its resources are in
  `dependency.service.container.resources` — `at_init` for the start (its `benchmark` is the
  minimum score for each core) and `at_most` for the limit. The `service` can be partial: only
  the resources and the architecture. A workload with no resources is always satisfiable.
  - `initial_environment_workload` is the load that the service needs to **start**. It is in
    the admission and in the cost: the `cost` of `GetServiceEstimatedCost` includes the
    starts of these children, and a start with too little `initial_mu` for them is refused
    (`workload_admission.ON_UNDERFUNDED`).
  - `possible_environment_workload` is the load that the service **can ask for later**. It is
    in the admission only, with no cost.

  At launch (`launch_service`), every clause of both fields must have a group whose workloads
  all fit somewhere — every limit of `at_most` and the minimum of `at_init.benchmark` — with
  local admission first, then known peers via `GetResourceAvailability` if
  `network.DELEGATE_EXECUTION` is on. The service is refused if a clause has no such group
  (`src/utils/cost_functions/workload_admission.py`). This proves existence, not a capacity
  reservation for `count` concurrent instances. How much is probed, and whether a clause that
  fits nowhere refuses the launch or only warns, are the `workload_admission` settings in
  `config.yaml`. See `docs/PACKING.md` and `docs/PRICING.md`.
- `workloads[].dependency` is optional (or may be `null`); without it the workload has no
  resources. It can identify the descendant with `hash`, embed a full or partial
  protobuf-shaped `service`, and independently declare whether the embedded service is
  complete (`is_completed`) or whether the complete artifact already exists in the parent filesystem (`on_filesystem`). Hash values use hexadecimal;
  hash type defaults to `sha3_256` and can be selected explicitly with
  `{ "type": "sha3_256", "value": "<hex>" }`.
- A nested `dependency.service` uses the protobuf `Service` JSON shape. In particular,
  resources belong at `service.container.resources`, while descendant workload declarations
  remain at `service.initial_environment_workload` and `service.possible_environment_workload`.

## Filesystem Metadata Xattrs Contract

Each `container.filesystem.branch[*]` element includes a metadata contract in
`branch.xattrs` so Cloud Hypervisor can rebuild an `ext4` with the original
filesystem metadata.

Reserved keys:

- `mode`
- `uid`
- `gid`
- `mtime_ns`
- `device.major`
- `device.minor`
- `device.is_block`

Encoding rules:

- All values are UTF-8 bytes containing base-10 integers.
- `device.is_block` must be `0` or `1`.
- Non-device elements (`file`, `dir`, `symlink`) must encode:
  - `device.major = 0`
  - `device.minor = 0`
  - `device.is_block = 0`

Compatibility behavior:

- Legacy services without these keys are still accepted by Cloud Hypervisor
  builder, using the previous executable fallback heuristic.
- Partial or malformed metadata is treated as an integrity error.
- The fallback heuristic is **not** available to a `read_only_filesystem` service:
  it cannot restore a uid or gid and cannot produce a device node, and a read-only
  image offers no way to correct either from inside the guest. For those services
  every key above is required on every entry, which this packer always emits.
