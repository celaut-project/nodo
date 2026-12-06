use std::fs;

// The TUI compiles the repository's ONE canonical proto, at ../../../contract. It used
// to keep its own copy under tui/protos, which silently drifted: `Service.Api.slot`
// ended up as field 4 here and field 1 in the canonical schema, so the two spoke
// incompatible wire formats while `protos/README.md` declared them identical. A
// second copy of a wire contract has no way to stay honest; there is now only one.
const PROTO_DIR: &str = "../../../contract";
// The local record of a service in the registry (`registry.Metadata`). It is not part of the
// contract and never goes on the wire, so it lives apart from `celaut.proto`.
const REGISTRY_PROTO_DIR: &str = "../../../protos";

fn main() {
    // Tells cargo to rerun the build script if the .proto files change.
    println!("cargo:rerun-if-changed={PROTO_DIR}/celaut.proto");
    println!("cargo:rerun-if-changed={PROTO_DIR}/buffer.proto");
    println!("cargo:rerun-if-changed={REGISTRY_PROTO_DIR}/registry.proto");

    fs::create_dir_all("src/protos").expect("Failed to create protos directory");

    // The OFFER page (issue #700) compares this hash with the `celaut.proto` that it finds
    // at run time. A prebuilt binary can run beside a contract of another version. The
    // page then warns, because the messages and comments it shows come from this build.
    {
        use sha2::{Digest, Sha256};
        let proto = fs::read(format!("{PROTO_DIR}/celaut.proto")).expect("celaut.proto");
        let hash: String = Sha256::digest(&proto).iter().map(|b| format!("{b:02x}")).collect();
        println!("cargo:rustc-env=NODO_PROTO_SHA256={hash}");
    }

    // prost-build shells out to `protoc`. nodo hosts (and the WSL rootfs) don't
    // ship a system protoc, so `nodo tui` failed to build. Point prost-build at a
    // vendored protoc binary so the TUI builds with no external protobuf install.
    let protoc = protoc_bin_vendored::protoc_bin_path().expect("vendored protoc unavailable");
    std::env::set_var("PROTOC", protoc);

    // Tell prost-build where to find the .proto file and output the Rust file.
    //
    // The same run writes `celaut_doc.binpb` in OUT_DIR: a `FileDescriptorSet` with the
    // source info, so it holds the comments of the messages and of the fields. The
    // OFFER page embeds it (`contract_model.rs`), so the binary shows the comments of
    // the proto it was built with, and it needs no file of the installation for them.
    let doc_set = std::path::Path::new(&std::env::var("OUT_DIR").expect("OUT_DIR"))
        .join("celaut_doc.binpb");
    prost_build::Config::new()
        .out_dir("src/protos")
        .file_descriptor_set_path(&doc_set)
        .protoc_arg("--experimental_allow_proto3_optional")
        .compile_protos(&[format!("{PROTO_DIR}/celaut.proto")], &[PROTO_DIR])
        .expect("Failed to compile protobuf files");

    // The registry record names `celaut.Hash`: point it at the module that holds celaut.rs
    // (`crate::app::protos`) rather than generate celaut.rs a second time.
    prost_build::Config::new()
        .out_dir("src/protos")
        .protoc_arg("--experimental_allow_proto3_optional")
        .extern_path(".celaut", "crate::app::protos")
        .compile_protos(
            &[format!("{REGISTRY_PROTO_DIR}/registry.proto")],
            &[PROTO_DIR, REGISTRY_PROTO_DIR],
        )
        .expect("Failed to compile registry.proto");
}
