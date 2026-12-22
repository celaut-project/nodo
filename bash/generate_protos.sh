#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
# contract/ holds the specification (celaut.proto, its extensions, buffer.proto from
# bee-rpc). protos/ is the Python package of nodo: the generated code goes there, with the
# formats of nodo only (pack.proto, registry.proto, invite.proto).
CONTRACT_DIR="${ROOT_DIR}/contract"
PROTO_DIR="${ROOT_DIR}/protos"

# contract/buffer.proto is compiled for the Rust TUI (src/commands/tui/build.rs)
# and is kept on disk so celaut.proto's `import "buffer.proto";` resolves here,
# but it is deliberately NOT passed to --python_out / --grpc_python_out below:
# bee-rpc-over-grpc-py vendors its own compiled buffer_pb2, and the generated
# celaut_pb2.py must import that one. protoc writes `import buffer_pb2`, so the step
# after the generation changes it to `from bee_rpc import buffer_pb2`. Generating a
# second, independent buffer_pb2.py here would make Python's protobuf descriptor pool
# reject one of the two with "duplicate file name buffer.proto" as soon as both
# got imported into the same process.
# After the generation, contract/scripts/gateway.py writes the descriptor of the layer
# celaut-gateway from celaut.proto and its comments. The node reads that file.
if python3 -c "import grpc_tools.protoc" >/dev/null 2>&1; then
  python3 -m grpc_tools.protoc \
    -I"${CONTRACT_DIR}" \
    --python_out="${PROTO_DIR}" \
    --grpc_python_out="${PROTO_DIR}" \
    "${CONTRACT_DIR}/celaut.proto" \
    --experimental_allow_proto3_optional

  # The extensions (Chat, Observe, Succession) are services of their own, each with its own formal.
  # The first -I makes the file name chat.proto, so the output is protos/chat_pb2.py.
  # They import celaut.proto from CONTRACT_DIR.
  python3 -m grpc_tools.protoc \
    -I"${CONTRACT_DIR}/extensions" \
    -I"${CONTRACT_DIR}" \
    --python_out="${PROTO_DIR}" \
    --grpc_python_out="${PROTO_DIR}" \
    "${CONTRACT_DIR}/extensions/chat.proto" \
    "${CONTRACT_DIR}/extensions/observe.proto" \
    "${CONTRACT_DIR}/extensions/succession.proto" \
    --experimental_allow_proto3_optional

  python3 -m grpc_tools.protoc \
    -I"${PROTO_DIR}" \
    -I"${CONTRACT_DIR}" \
    --python_out="${PROTO_DIR}" \
    "${PROTO_DIR}/pack.proto" \
    "${PROTO_DIR}/registry.proto" \
    --experimental_allow_proto3_optional

  python3 -m grpc_tools.protoc \
    -I"${PROTO_DIR}" \
    --python_out="${PROTO_DIR}" \
    "${PROTO_DIR}/invite.proto"
else
  protoc \
    -I"${CONTRACT_DIR}" \
    --python_out="${PROTO_DIR}" \
    "${CONTRACT_DIR}/celaut.proto" \
    --experimental_allow_proto3_optional

  protoc \
    -I"${CONTRACT_DIR}/extensions" \
    -I"${CONTRACT_DIR}" \
    --python_out="${PROTO_DIR}" \
    "${CONTRACT_DIR}/extensions/chat.proto" \
    "${CONTRACT_DIR}/extensions/observe.proto" \
    "${CONTRACT_DIR}/extensions/succession.proto" \
    --experimental_allow_proto3_optional

  protoc \
    -I"${PROTO_DIR}" \
    -I"${CONTRACT_DIR}" \
    --python_out="${PROTO_DIR}" \
    "${PROTO_DIR}/pack.proto" \
    "${PROTO_DIR}/registry.proto" \
    --experimental_allow_proto3_optional

  protoc \
    -I"${PROTO_DIR}" \
    --python_out="${PROTO_DIR}" \
    "${PROTO_DIR}/invite.proto"
fi

# Import the buffer_pb2 of bee-rpc, not a local one (see the comment at the top).
sed -i 's/^import buffer_pb2 as buffer__pb2$/from bee_rpc import buffer_pb2 as buffer__pb2/' \
  "${PROTO_DIR}/celaut_pb2.py" "${PROTO_DIR}/celaut_pb2_grpc.py" \
  "${PROTO_DIR}/succession_pb2.py" "${PROTO_DIR}/succession_pb2_grpc.py"

# The descriptor of the layer celaut-gateway. It compiles celaut.proto with
# grpc_tools.protoc, so it needs grpcio-tools.
if python3 -c "import grpc_tools.protoc" >/dev/null 2>&1; then
  (cd "${ROOT_DIR}" && python3 -m contract.scripts.gateway)
else
  echo "Warning: grpcio-tools is not installed: contract/scripts/gateway.py did not run." >&2
fi

# bash/requirements.txt pins the node's protobuf runtime to 4.25.8 (bee-rpc sets only a
# lower limit), so the gencode has to stay in the 4.x line. A protoc from the 5.x line
# onwards emits a `runtime_version.ValidateProtobufRuntimeVersion` call that the pinned
# runtime does not even export, and the node dies on import. Catch it here instead of at
# install time: generate with grpcio-tools==1.56.0.
if grep -l "runtime_version" "${PROTO_DIR}"/*_pb2.py >/dev/null 2>&1; then
  echo "Error: the generated code targets a protobuf runtime newer than the pinned 4.25.8." >&2
  echo "Regenerate with 'pip install grpcio-tools==1.56.0' in scope." >&2
  exit 1
fi
