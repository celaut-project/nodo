// Compiles ../../../celaut.proto into a FileDescriptorSet with source info. It holds the
// comments of the messages and of the fields. The library embeds it (`ProtoDoc`).
fn main() {
    println!("cargo:rerun-if-changed=../../../celaut.proto");
    println!("cargo:rerun-if-changed=../../../buffer.proto");
    let protoc = protoc_bin_vendored::protoc_bin_path().expect("vendored protoc unavailable");
    std::env::set_var("PROTOC", protoc);
    let out = std::path::PathBuf::from(std::env::var("OUT_DIR").expect("OUT_DIR"));
    prost_build::Config::new()
        .out_dir(&out)
        .file_descriptor_set_path(out.join("celaut_doc.binpb"))
        .protoc_arg("--experimental_allow_proto3_optional")
        .compile_protos(&["../../../celaut.proto"], &["../../.."])
        .expect("Failed to compile celaut.proto");
}
