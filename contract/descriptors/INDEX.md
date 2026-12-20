# Index of the descriptors

This file has two parts. The first part lists the descriptor files that exist. It is
generated: do not edit it. The second part lists the descriptors that nodo needs and
that have no file yet.

## 1. The descriptors that exist

<!-- BEGIN GENERATED: python -m src.utils.descriptor_file -->

The id is `<type>:<digest>` of the formal (REASON 6.3), with blake2b-256: the
algorithm that nodo uses. Another algorithm gives other ids for the same bytes.
The id is a tool for the files of this folder. It is not on the wire: a `ref` in an
artifact is an index into its bibliography, and the bibliography holds the documents.

| File | Tags | Id |
| --- | --- | --- |
| [`architectures/linux-amd64.descriptor`](architectures/linux-amd64.descriptor) | linux-amd64, linux/amd64, amd64, x86_64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cff888bb1a60c5ddb69776c8c13e156f37b95931655d0314735bb0e0016d2a1a` |
| [`architectures/linux-arm64-any-page.descriptor`](architectures/linux-arm64-any-page.descriptor) | linux-arm64-any-page, linux/arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4eaf9c1a1c1f33cd73141e1c9e43112f0e3eeda491d2fd44484a434ddc48d32f` |
| [`architectures/linux-arm64.descriptor`](architectures/linux-arm64.descriptor) | linux-arm64, linux/arm64, arm64, aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:09a536d386c89bcc778145dd73b5b340c108e08f736a2e44241a3a400b55c31d` |
| [`balance_movements/build.descriptor`](balance_movements/build.descriptor) | build | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1dff79144b17216982833f351eaf9f496eaf9587eb27772dc0fa035033a9810e` |
| [`balance_movements/child-bound.descriptor`](balance_movements/child-bound.descriptor) | child-bound, child bound | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e570b25f88442bc5994f5ea70766936da811f388ed7648a30b8d7a3a1ac8ab7` |
| [`balance_movements/child-start.descriptor`](balance_movements/child-start.descriptor) | child-start, child start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3fe3237ca8a2fa56dbda7ea4fbdd3c14583ac06ca17714c574be98efd6799318` |
| [`balance_movements/credit.descriptor`](balance_movements/credit.descriptor) | credit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dfb8ee2cc844fb25d54286dcf20b0dd91baaa585ccea82699ce3687c0ca316b4` |
| [`balance_movements/debit.descriptor`](balance_movements/debit.descriptor) | debit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1f887ed003746ce2e97e384a3a4b9423ea265aabc8527bb2f621433a115e951a` |
| [`balance_movements/deposit.descriptor`](balance_movements/deposit.descriptor) | deposit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:adc068c2875431a90b2a6224507e824fd442341fa49a34300986c415501a619b` |
| [`balance_movements/hibernate.descriptor`](balance_movements/hibernate.descriptor) | hibernate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:88f36cacc6c508b0d3bcd12750e7fc6181de2269df4e9bf4c2673b06feee2f4c` |
| [`balance_movements/maintenance.descriptor`](balance_movements/maintenance.descriptor) | maintenance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:37dffe11692b2cc3955d45ceebd2ee651c450f221474b9b6564757ccd657a6b5` |
| [`balance_movements/refund.descriptor`](balance_movements/refund.descriptor) | refund | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:99dac3a05cc3ca1cae64a1fe9cfe892943d472647876b44621b663afae790ea0` |
| [`balance_movements/resource-change.descriptor`](balance_movements/resource-change.descriptor) | resource-change, resource change | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6bbeaf62e5f36f9db9566e67697bf07290d11d69884619b1bb86ce2fc6105db9` |
| [`balance_movements/start.descriptor`](balance_movements/start.descriptor) | start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a013aec86945862a1383f24c0771af946bb5bba1f1c1c0089a6918022de825c0` |
| [`balance_movements/statement-query.descriptor`](balance_movements/statement-query.descriptor) | statement-query, statement query | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bf41f1f14c130e644753d1b49fc8fec6445585b1e66f82c352667170aab0c236` |
| [`balance_movements/stop.descriptor`](balance_movements/stop.descriptor) | stop | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5da656435f842abc0195da5a43605e93f6289deb28e269f36d9b48c4c4d7691e` |
| [`balance_movements/top-up.descriptor`](balance_movements/top-up.descriptor) | top-up, top up | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:363d598d822b23e4102214a9c167d052178b5e7143783d80740c4ec9238210a8` |
| [`balance_movements/tunnel.descriptor`](balance_movements/tunnel.descriptor) | tunnel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cab1671cffe171882edd92076f1920d7a23d922285a876612537e11cd88b4933` |
| [`balance_movements/wake.descriptor`](balance_movements/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aecc8f5c97fcf75614aab30912dcb879689c32bc34bea1ea826eb102442b9fd4` |
| [`balance_movements/withdrawal.descriptor`](balance_movements/withdrawal.descriptor) | withdrawal | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35e6ac7d42b10eee9484c08a438b588c6b1c98d00f5999c8ad090813ce8d64ac` |
| [`classes/architecture.descriptor`](classes/architecture.descriptor) | architecture, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ff40095b5310507e5bdd011ea45ffdb4333e99310ee4f56f9504830b3fc50cc4` |
| [`classes/benchmark.descriptor`](classes/benchmark.descriptor) | benchmark, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d92259df4a04ecbc98eda8cec8dde03b3344f7af2c93174aa3e40db526e0b3e` |
| [`classes/concept.descriptor`](classes/concept.descriptor) | concept, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf7cb7931d4c9f6ac39adea5598f68ff46b63c7ae37c69e44545f24a0b8afd2d` |
| [`classes/condition.descriptor`](classes/condition.descriptor) | condition, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06ffa6854808a4681f0650ac51724dfdbad3b200564f713477f843e7c1287c1b` |
| [`classes/domain.descriptor`](classes/domain.descriptor) | domain, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:666f659ac9f13b4d2355057a73dfccc9479cc731c15ab89d46012b18fc9146f6` |
| [`classes/fact.descriptor`](classes/fact.descriptor) | fact, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d5aeb00743a0331b44590f43790180f635890466b476d53bb483b1f6a0be2f32` |
| [`classes/fault-reason.descriptor`](classes/fault-reason.descriptor) | fault-reason, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fe312ffa3f77c619d7e9507cb67c7e2078cfa4f1de5f5f2017415e9d1ec0601c` |
| [`classes/format.descriptor`](classes/format.descriptor) | format, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f7e080d8a3d762e927048613ad693eb8ab5f3fd9885423ef005b038c40ecb2b` |
| [`classes/layer.descriptor`](classes/layer.descriptor) | layer, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5525a393d2d24c6ba2dbe3dbb4f366bf7ff17a7e2265f9dce440841890ffb313` |
| [`classes/ledger.descriptor`](classes/ledger.descriptor) | ledger, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e2ebec5293728fa96180a4aad8a841195bf2edbab6d819e61ba5894f8328f32` |
| [`classes/lexicon.descriptor`](classes/lexicon.descriptor) | lexicon, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8bb3ee4550ba0fe55e5f3e32e1ba3501e438120a84dcc70e3bad2de703918b3f` |
| [`classes/limit.descriptor`](classes/limit.descriptor) | limit, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4fbe218b32357671cdf9fb85b16c49671c2158b7ba36696812659193f6788202` |
| [`classes/movement-kind.descriptor`](classes/movement-kind.descriptor) | movement-kind, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f2dbf7504bad06ee2e3aad9f12c3ef7791d1fff89ffcba1b1845c15cd5f6d5d4` |
| [`classes/opinion-type.descriptor`](classes/opinion-type.descriptor) | opinion-type, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dd6ad0b821d35146d1bcbf21299ac11da91103490327bd220adeefc1210b32e9` |
| [`classes/payment-protocol.descriptor`](classes/payment-protocol.descriptor) | payment-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:00d56223541e549d4f8e62e5b426345ade0c0259cfdb83ef44374e129a3c4b3c` |
| [`classes/promise.descriptor`](classes/promise.descriptor) | promise, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6339524a4573b0e8769475a912e32b73df025d48ed8d7ac0741c1e6db253be29` |
| [`classes/proof-of-work.descriptor`](classes/proof-of-work.descriptor) | proof-of-work, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:58de076a9c648d4fb71a2eea0a5ee53186ec313094d27ec66c4309681189b76a` |
| [`classes/rate.descriptor`](classes/rate.descriptor) | rate, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e0180a8efcba0b55dc1101ef482537350efa3e1530174b7fd270e423bff57df` |
| [`classes/reputation-protocol.descriptor`](classes/reputation-protocol.descriptor) | reputation-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:643280dd10759115d18629ec9b453c3c9f914667366eba955d72799c21c0c504` |
| [`classes/resource.descriptor`](classes/resource.descriptor) | resource, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4bfa94527bfced8035eea707f7ec317d218ad859cb670d98f1c18287f22ad8bb` |
| [`classes/schema.descriptor`](classes/schema.descriptor) | schema, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b9b819876e4e93219b823e7a02bd46ae4786d6ed933c3c591e508dc168ea7c3` |
| [`classes/setting.descriptor`](classes/setting.descriptor) | setting, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e48dcd0a56811ecc75744d4e20ccd30f924bb6b1217e208f3400dca4b70bc67f` |
| [`classes/signature-scheme.descriptor`](classes/signature-scheme.descriptor) | signature-scheme, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e2b925799fc53dd53642bf69d482ea642c5c8774127530f00e654af3859bafc8` |
| [`classes/source.descriptor`](classes/source.descriptor) | source, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45166512ff5cb7597e1f6c26d4f7c870a4874da068d9274ba5ab65bf58e81fd8` |
| [`concepts/armv8.0-a.descriptor`](concepts/armv8.0-a.descriptor) | armv8.0-a, aarch64-baseline | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2f5fe5cb2fe002769479ac384fdde47868a04a2c7f6c7bb19b92e7b47ab78403` |
| [`concepts/bitcoin-proof-of-work.descriptor`](concepts/bitcoin-proof-of-work.descriptor) | bitcoin-proof-of-work, sha256d-pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e06932ab6af4b39c817a15a98f8ab46d99abc7a93937cc8eb0ebfe648140b249` |
| [`concepts/block-device.descriptor`](concepts/block-device.descriptor) | block-device, disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6f624634c45c692f64dc58302be93d8c3608b00b809bb8e4e633e0061f156547` |
| [`concepts/core.descriptor`](concepts/core.descriptor) | core, virtual cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06b166d083707d5e22e876e06752b397b961b57898d0172e8575bb8391a3ad02` |
| [`concepts/edwards25519-point-bytes.descriptor`](concepts/edwards25519-point-bytes.descriptor) | edwards25519-point-bytes, point as 32 bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:288e8ac62fb210ed44a4fd1b29bcdade8164aa057d57f0d335f760d2bee714ea` |
| [`concepts/edwards25519.descriptor`](concepts/edwards25519.descriptor) | edwards25519, curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:868c0189b80c286707bc6a72ff9c76c38bf7e254e14060a3f1aba4ae6c1c0bfd` |
| [`concepts/ergo-proof-of-work.descriptor`](concepts/ergo-proof-of-work.descriptor) | ergo-proof-of-work, autolykos2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4d7b4ee8bcc52f91cac4037db6760545dd2a1d519f458a47a34c035479628343` |
| [`concepts/field-25519.descriptor`](concepts/field-25519.descriptor) | field-25519, numbers modulo 2^255-19 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:91c063b55c18b9b1f118b84bf026ad45ee900d43a6424dea39be44b184c38536` |
| [`concepts/instance.descriptor`](concepts/instance.descriptor) | instance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b8d68c8c604b9088f5ef6f63834a394e77b224fce3608bc1cb7b610755e6116b` |
| [`concepts/ledger.descriptor`](concepts/ledger.descriptor) | ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b8809754f5d701c813a31714379dba04abad3a2756691ae8bd9f9d394909ab4c` |
| [`concepts/linux-kernel-image-arm64.descriptor`](concepts/linux-kernel-image-arm64.descriptor) | linux-kernel-image-arm64, image | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7206f9a47bf02a81d106628baabea5d418207397ba5fecc820b2ed622d5ea0aa` |
| [`concepts/linux-kernel-image-x86-64.descriptor`](concepts/linux-kernel-image-x86-64.descriptor) | linux-kernel-image-x86-64, bzimage | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1523cb864debb9fd7da861fc9424e5cf9608ceab28fadf27c044d20180098627` |
| [`concepts/linux-syscalls-aarch64.descriptor`](concepts/linux-syscalls-aarch64.descriptor) | linux-syscalls-aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:afe1c522138259774f3a69530296349a06dcedfa5648c5cbde32518d05f343d8` |
| [`concepts/linux-syscalls-x86-64.descriptor`](concepts/linux-syscalls-x86-64.descriptor) | linux-syscalls-x86-64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8e872b91f0ae9943d514e7efd8161a00bd26b5fac593edefc354ee6bac59d3d4` |
| [`concepts/movement.descriptor`](concepts/movement.descriptor) | movement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa34bbfa9a711256c881bed4c504a787a404c80aa4e3fc1f040b2fb4dd21e10d` |
| [`concepts/node.descriptor`](concepts/node.descriptor) | node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f6394135a34c19e4484ad604e680a23f2637c7e81d7c21e012edc3a1ba07f0c8` |
| [`concepts/number-in-bytes.descriptor`](concepts/number-in-bytes.descriptor) | number-in-bytes, little-endian, big-endian | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:37837bc9c71a4daa913d8a251f4ddc7945684a5624673fdd18398f3bc5bbd5eb` |
| [`concepts/pci-function-id.descriptor`](concepts/pci-function-id.descriptor) | pci-function-id, pci-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:09fe868b69072760a8524b55bfb405512b1dd3ccd4f82c2165e2ba9c2ec75345` |
| [`concepts/ram.descriptor`](concepts/ram.descriptor) | ram, memory | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1b29846e39374682b58f40a7b0bb88313ae6d521de935d2c6314b86731baee8f` |
| [`concepts/service.descriptor`](concepts/service.descriptor) | service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:da41fedf270028d947c47d2ff2aa610202dfc7d8336323bd062d34fbcf6d82ec` |
| [`concepts/sha-256.descriptor`](concepts/sha-256.descriptor) | sha-256, hash, digest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:58956cb3baa5cd233da665954ebdf41efaa6e61e8a96da86d9e359be142d797a` |
| [`concepts/sha-512.descriptor`](concepts/sha-512.descriptor) | sha-512, hash, digest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c37162e2f97d64f31febc996885adf8664949796c32fac0d5465b82c6929d002` |
| [`concepts/usb-device-id.descriptor`](concepts/usb-device-id.descriptor) | usb-device-id, usb-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a092e6cffb6af16068d5f465d417f0f518ee0eeccb844839603d1441d3a32ff9` |
| [`concepts/utc.descriptor`](concepts/utc.descriptor) | utc, coordinated universal time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ffa2dd6cdb277758190882b72b55cfb466d01036a81db675253db89bfd32022c` |
| [`concepts/utf-8.descriptor`](concepts/utf-8.descriptor) | utf-8 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f5eb536102e1bae9f753e2e2205d3e2aac7e71d4985ceed937e9d619de745963` |
| [`concepts/virtual-machine.descriptor`](concepts/virtual-machine.descriptor) | virtual-machine, guest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:571fc67fcca90e21767414c98a3a51a639909bf99f7487361adfd5e10b2b9efc` |
| [`concepts/x86-64-v1.descriptor`](concepts/x86-64-v1.descriptor) | x86-64-v1 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:acaec86b562517413ce0857ec32ed7c446b0969c8d868c7b7fef62bd8fe46057` |
| [`contracts/payment/bitcoin-p2wpkh.descriptor`](contracts/payment/bitcoin-p2wpkh.descriptor) | bitcoin-p2wpkh | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02cff5effac6364eb9dd4b1cf2408f0d41e2029292aa928666f36245bf9e1eea` |
| [`contracts/payment/ergo-p2pk.descriptor`](contracts/payment/ergo-p2pk.descriptor) | ergo-p2pk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3dfb25aac4b250cc5f96b798657d99f77ef87d0e34010e283620709cab09d720` |
| [`contracts/reputation/ergo-reputation-proof.descriptor`](contracts/reputation/ergo-reputation-proof.descriptor) | ergo-reputation-proof, reputation proof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02a84bc737103bdd3b2dc86b2b74c9f0d76df07a04f8d11d23e9d93028e6a630` |
| [`dependency_sources/service-file.descriptor`](dependency_sources/service-file.descriptor) | service-file, on_filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2477a8327e00ec6562c34db0c49730bec155a110a781f76910d1ecec2b03a245` |
| [`documents/arm-ddi0487a-k.descriptor`](documents/arm-ddi0487a-k.descriptor) | arm-ddi0487a-k | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a68372439e40e88e0d0c8be4f75da22bef82f830426d6a199d1e77ed8f3f58fc` |
| [`documents/arm-den0022c.descriptor`](documents/arm-den0022c.descriptor) | arm-den0022c | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1ce9ce450505430b3eb1f4aca566ecbbc7feba4be0829ada65b91a2af9a0ac03` |
| [`documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor`](documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor) | bitcoin-core-28.1-arith_uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:44f27be6c1e6bfcf784f3f776e555b1c8c63acc02f53ab4adfd50f1993a16fd9` |
| [`documents/bitcoin-core-28.1-chain.cpp.descriptor`](documents/bitcoin-core-28.1-chain.cpp.descriptor) | bitcoin-core-28.1-chain.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:66fb0e7b0371004748e27f72be210224cca2a117016a3ebe2d855c01bde29a9b` |
| [`documents/bitcoin-core-28.1-chainparams.cpp.descriptor`](documents/bitcoin-core-28.1-chainparams.cpp.descriptor) | bitcoin-core-28.1-chainparams.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ebe59aaf7e375d28d4862daa4349219622cfe3aa37aabd3a402eecd86e9235d0` |
| [`documents/bitcoin-core-28.1-consensus-amount.h.descriptor`](documents/bitcoin-core-28.1-consensus-amount.h.descriptor) | bitcoin-core-28.1-consensus-amount.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5860a5d021e17fdbf39c5a47ce2016c3bfd39c53402f05fe3b9e5a374da7752a` |
| [`documents/bitcoin-core-28.1-consensus-params.h.descriptor`](documents/bitcoin-core-28.1-consensus-params.h.descriptor) | bitcoin-core-28.1-consensus-params.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:61cab26a02e5b5fd474dda94a604d76d131dd7cc2822384c39e352e1bce2e284` |
| [`documents/bitcoin-core-28.1-hash.h.descriptor`](documents/bitcoin-core-28.1-hash.h.descriptor) | bitcoin-core-28.1-hash.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b67fb457cc563bd45ba24841763b295b645af711d3a3c8d923b22c8ce19b09e5` |
| [`documents/bitcoin-core-28.1-policy-policy.h.descriptor`](documents/bitcoin-core-28.1-policy-policy.h.descriptor) | bitcoin-core-28.1-policy-policy.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c7266dc2808d00def21ad33bd12e1dacf6281874241f772a19e7ff952b1f3fda` |
| [`documents/bitcoin-core-28.1-pow.cpp.descriptor`](documents/bitcoin-core-28.1-pow.cpp.descriptor) | bitcoin-core-28.1-pow.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cdb2fea37aca5158fe0614053b067663c0e375c945e187e314a853babdc2d3b8` |
| [`documents/bitcoin-core-28.1-primitives-block.cpp.descriptor`](documents/bitcoin-core-28.1-primitives-block.cpp.descriptor) | bitcoin-core-28.1-primitives-block.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b09120a32b7c1575460f63e5a89e9c5b52d534e316f3b9d16d28623cbb2c07c2` |
| [`documents/bitcoin-core-28.1-primitives-block.h.descriptor`](documents/bitcoin-core-28.1-primitives-block.h.descriptor) | bitcoin-core-28.1-primitives-block.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d71d20a15d58589f83d191e858a89c5a1ca82086a9147f7d49195dd427556b5` |
| [`documents/bitcoin-core-28.1-primitives-transaction.h.descriptor`](documents/bitcoin-core-28.1-primitives-transaction.h.descriptor) | bitcoin-core-28.1-primitives-transaction.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0a5a932e7e2078b378a5455251fb5fc86b9b31ef037ed98a78c0fb9241726a75` |
| [`documents/bitcoin-core-28.1-script-script.h.descriptor`](documents/bitcoin-core-28.1-script-script.h.descriptor) | bitcoin-core-28.1-script-script.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7e5fc816ec19eb16566e0a51bd31910a3572384b7a817d8c55e611ef09566a90` |
| [`documents/bitcoin-core-28.1-signet.cpp.descriptor`](documents/bitcoin-core-28.1-signet.cpp.descriptor) | bitcoin-core-28.1-signet.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ee045d402039490058e8c40371333243d15fd452882d5530c529b2151c14ea5e` |
| [`documents/bitcoin-core-28.1-uint256.cpp.descriptor`](documents/bitcoin-core-28.1-uint256.cpp.descriptor) | bitcoin-core-28.1-uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9279534836b2d7d58b3102eda1d8913103035d4f7ec1ce1016b2467a8caf3178` |
| [`documents/buffer-proto.descriptor`](documents/buffer-proto.descriptor) | buffer-proto | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6db392dcc06684db71b9cffec84a29a60689131005a573ce2a3ba9f1f30144cd` |
| [`documents/busybox-1.37.0-linux-amd64.descriptor`](documents/busybox-1.37.0-linux-amd64.descriptor) | busybox-1.37.0-linux-amd64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf438e837c7621b5c1d6910f2f04acef334b5ffe9e6662817b9f58dd9b50a2f0` |
| [`documents/busybox-1.37.0-linux-arm64.descriptor`](documents/busybox-1.37.0-linux-arm64.descriptor) | busybox-1.37.0-linux-arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5298ea6df9a06152c7396819ac2da97cb5a1364532ab9f9b0f93f1ec2cc39e5c` |
| [`documents/busybox-1.37.0-source.descriptor`](documents/busybox-1.37.0-source.descriptor) | busybox-1.37.0-source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f442ffae40c4f2e5a25391961bb903341591e0a201d89767268f9ad89a3c3dbc` |
| [`documents/bzip2-1.0.8-manual.descriptor`](documents/bzip2-1.0.8-manual.descriptor) | bzip2-1.0.8-manual | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cddd78e3c0ff743d11d54ec728959d9e74ede637001d491a7d1442f129d974ac` |
| [`documents/celaut-proto-amount.descriptor`](documents/celaut-proto-amount.descriptor) | celaut-proto-amount, celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:40aa379d31aa89122e2e552156696688492ca6ff5174c8a8d28fd474725ddcee` |
| [`documents/celaut-proto-architecture-resources.descriptor`](documents/celaut-proto-architecture-resources.descriptor) | celaut-proto-architecture-resources, celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cc29b5d6fe372d8a2ad8a086c53ba46d7b98135aad81da30dd7e160c7c798629` |
| [`documents/celaut-proto-balance-movement.descriptor`](documents/celaut-proto-balance-movement.descriptor) | celaut-proto-balance-movement, celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ab96b626f603bb103d8121d7ad327ded86a363e662719fed3433ce60f5b39bf8` |
| [`documents/celaut-proto-balance-statement.descriptor`](documents/celaut-proto-balance-statement.descriptor) | celaut-proto-balance-statement, celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2bb332317f62961c09d275ca1ea5c256c7871fa8dd25c099588747cbb07cd857` |
| [`documents/celaut-proto-bytes-key-value.descriptor`](documents/celaut-proto-bytes-key-value.descriptor) | celaut-proto-bytes-key-value, celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:66b7504c2548f709f0fd6ffa616a43ccb3354fe70ddf8513690ed1e9bdf8f755` |
| [`documents/celaut-proto-client.descriptor`](documents/celaut-proto-client.descriptor) | celaut-proto-client, celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:55640546db62c977c47760333a4d5bd6d5296a1eab8f1d636870eb5183034ffb` |
| [`documents/celaut-proto-contract-rate.descriptor`](documents/celaut-proto-contract-rate.descriptor) | celaut-proto-contract-rate, celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cceb4e0eaa363502a4294cf525af78ac00797d21396f4e40bc55d63f199bb457` |
| [`documents/celaut-proto-contract.descriptor`](documents/celaut-proto-contract.descriptor) | celaut-proto-contract, celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:576e41d683b8a11a343e5c9e3cd2621ee39ba67d3460ecd02eedb6067190a63b` |
| [`documents/celaut-proto-descriptor-key-value.descriptor`](documents/celaut-proto-descriptor-key-value.descriptor) | celaut-proto-descriptor-key-value, celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2fd6ba25d48bbdf02ae0355440a348ac4e68d98e70dbd95eabcbd57b24543f57` |
| [`documents/celaut-proto-descriptor.descriptor`](documents/celaut-proto-descriptor.descriptor) | celaut-proto-descriptor, celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4a56c093bc57095534db433ae103e24ed9fa6ebdfd39ee4de13a3d3df303b9be` |
| [`documents/celaut-proto-device.descriptor`](documents/celaut-proto-device.descriptor) | celaut-proto-device, celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2b1bf57443056194a0ed33d9e26975879964744701da1a426d7c00cf9d26a600` |
| [`documents/celaut-proto-estimated-cost.descriptor`](documents/celaut-proto-estimated-cost.descriptor) | celaut-proto-estimated-cost, celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:938b0dd0ccfb9994a42df1b42dc013034e117f4b6bb546c322d55e16e5d8c805` |
| [`documents/celaut-proto-event-chain.descriptor`](documents/celaut-proto-event-chain.descriptor) | celaut-proto-event-chain, celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:72e0bd77065ba1489319e6c98fa6b59fb8f02af21d8e19bf06769f91e91dbae3` |
| [`documents/celaut-proto-formal-part.descriptor`](documents/celaut-proto-formal-part.descriptor) | celaut-proto-formal-part, celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cb803d6ba59cc91040d338a12cc7d342855f3b8c8ad53a361c4f7a625d4bad1a` |
| [`documents/celaut-proto-hash.descriptor`](documents/celaut-proto-hash.descriptor) | celaut-proto-hash, celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9ad2ecb877a96dac6130a537e621d619aa529adfe3ac439b7a55ec02282b102e` |
| [`documents/celaut-proto-layer.descriptor`](documents/celaut-proto-layer.descriptor) | celaut-proto-layer, celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c7dc259951214505e545d89268e60fe9e16eacec134f04ddcdfeb7c78cf9294f` |
| [`documents/celaut-proto-limit.descriptor`](documents/celaut-proto-limit.descriptor) | celaut-proto-limit, celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:049e780d604abc8759e3daa0647ef5b0f6b6c9bbebbf7a5f05eec21191a56034` |
| [`documents/celaut-proto-peer.descriptor`](documents/celaut-proto-peer.descriptor) | celaut-proto-peer, celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ea662d57e41b1e284d7ffe1833f0c1a33bb011e7708c818d40f84c2cfaec9ff9` |
| [`documents/celaut-proto-policy.descriptor`](documents/celaut-proto-policy.descriptor) | celaut-proto-policy, celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:37d4ba6bb57cc4e454c0048896d16fb6fae141a516e954f933803444b1a4465f` |
| [`documents/celaut-proto-quantity.descriptor`](documents/celaut-proto-quantity.descriptor) | celaut-proto-quantity, celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:33c536ba04a1c5b19fc4d1a757ae6652997d064841af181b481e58699d9bfd8b` |
| [`documents/celaut-proto-rate.descriptor`](documents/celaut-proto-rate.descriptor) | celaut-proto-rate, celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:28dd4824b1db72a164fca5881034b544fdf8c708a42ecdc7963f38533ca36223` |
| [`documents/celaut-proto-reputation-opinion.descriptor`](documents/celaut-proto-reputation-opinion.descriptor) | celaut-proto-reputation-opinion, celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5deed4c7425a71d585f237d6cf66d871415de104ac95e411962125a5e597d06e` |
| [`documents/celaut-proto-reputation-proof.descriptor`](documents/celaut-proto-reputation-proof.descriptor) | celaut-proto-reputation-proof, celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7f7569619e357590afcf4d72da76bfe4764de6802734389d2a5687d50fb127e4` |
| [`documents/celaut-proto-service-api-slot.descriptor`](documents/celaut-proto-service-api-slot.descriptor) | celaut-proto-service-api-slot, celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:52a501e3c1f531170311d8af236cc20dee432578cb0fddd957a8fd5bef59b8b1` |
| [`documents/celaut-proto-service-api.descriptor`](documents/celaut-proto-service-api.descriptor) | celaut-proto-service-api, celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d7e5e2b8585f016ba21d637282710bd07b293645427c25072ebe11bf826f9e93` |
| [`documents/celaut-proto-service-container-init.descriptor`](documents/celaut-proto-service-container-init.descriptor) | celaut-proto-service-container-init, celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d3089334e529f7a2d274bcfc990079a1304695c70e58ec01017d97c2acb3833e` |
| [`documents/celaut-proto-service-container-resources.descriptor`](documents/celaut-proto-service-container-resources.descriptor) | celaut-proto-service-container-resources, celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c42fddae3f5ba0edfc97b9bd03712405567d78a2076d7ce21cf1b78efe116581` |
| [`documents/celaut-proto-service-container.descriptor`](documents/celaut-proto-service-container.descriptor) | celaut-proto-service-container, celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9b84e7d1edb1095686cb5aceff78b316ddf98d4c2a30895970649b6bf188d8d1` |
| [`documents/celaut-proto-service-network.descriptor`](documents/celaut-proto-service-network.descriptor) | celaut-proto-service-network, celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a6553acc0f3f7a2abee7ecf36610df6437c0215ddd48f91d711def2bb0a9fead` |
| [`documents/celaut-proto-service.descriptor`](documents/celaut-proto-service.descriptor) | celaut-proto-service, celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c10cbd2c230192aefc5730ae363ad474d839789ba99b9c188f86032cdb970896` |
| [`documents/celaut-proto-signed.descriptor`](documents/celaut-proto-signed.descriptor) | celaut-proto-signed, celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0da0342483acc396fbd277d3ccacaa9cb4aafed34df75d4acff8047284d2481e` |
| [`documents/celaut-proto-start-receipt.descriptor`](documents/celaut-proto-start-receipt.descriptor) | celaut-proto-start-receipt, celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aa03fc026e1632493e66509be6f0e0095bb9449392fda5501bdaa8c47ce847f1` |
| [`documents/celaut-proto-tunnel-checkpoint.descriptor`](documents/celaut-proto-tunnel-checkpoint.descriptor) | celaut-proto-tunnel-checkpoint, celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6871ba29be0c24e398c57078fc6d4a45cd09bab4919bcc377b1fc47d0d334eb8` |
| [`documents/celaut-proto-uri.descriptor`](documents/celaut-proto-uri.descriptor) | celaut-proto-uri, celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48faf8b4ff85373d04bed251d42e216c7223c0dd09e9da5736a403c859edf460` |
| [`documents/chat-proto-chat-chat-entry.descriptor`](documents/chat-proto-chat-chat-entry.descriptor) | chat-proto-chat-chat-entry, celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:915eccea214198fe9238e7dad77947302f2ca0cb9d353e0dd78ed71dbbb9be35` |
| [`documents/commonmark-0.31.2.descriptor`](documents/commonmark-0.31.2.descriptor) | commonmark-0.31.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ad3cf52a74ff495f0c80af1eb7a25089eec0449bfdfa5d8a427afcd9c6c72597` |
| [`documents/devicetree-specification-v0.4.descriptor`](documents/devicetree-specification-v0.4.descriptor) | devicetree-specification-v0.4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35fcfe29a6b295b13cb18bd6b460a01b2a98cd120252df9b45e51afedcada39d` |
| [`documents/dt-schema-v2026.09-chosen.descriptor`](documents/dt-schema-v2026.09-chosen.descriptor) | dt-schema-v2026.09-chosen | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2a6d9948c16dad2e0bf8b91cc91222829851a14b87cd21ae7c374b19d844d468` |
| [`documents/dt-schema-v2026.09-types.descriptor`](documents/dt-schema-v2026.09-types.descriptor) | dt-schema-v2026.09-types | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:765590555f9d74a32781037bd34e46b46f674d2505dcf851a5887425657a5b9c` |
| [`documents/ergo-6.0.8-application-conf.descriptor`](documents/ergo-6.0.8-application-conf.descriptor) | ergo-6.0.8-application-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4160266f6ea0f2073527a87ee61f65e188fc854288ffbbea7c3b16e9c9e85b9b` |
| [`documents/ergo-6.0.8-autolykos-pow-scheme.descriptor`](documents/ergo-6.0.8-autolykos-pow-scheme.descriptor) | ergo-6.0.8-autolykos-pow-scheme | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b867e855b110e4a7f3bdfdcf34d90e6b79e6da11ddbce701317f345f584828a3` |
| [`documents/ergo-6.0.8-autolykos-solution.descriptor`](documents/ergo-6.0.8-autolykos-solution.descriptor) | ergo-6.0.8-autolykos-solution | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:78ad6ed934d5f140d6268ebc9b79f5bb7a83947af6334d2a08a37b58ff556be2` |
| [`documents/ergo-6.0.8-constants.descriptor`](documents/ergo-6.0.8-constants.descriptor) | ergo-6.0.8-constants | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:be181f1431ffeaf67c1c602805d6c7599844004f4006601795993495929112b1` |
| [`documents/ergo-6.0.8-difficulty-adjustment.descriptor`](documents/ergo-6.0.8-difficulty-adjustment.descriptor) | ergo-6.0.8-difficulty-adjustment | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1ebb59ae4585a32b08c9f40f6453fb83e97b40c62b9635829c5606d93b3684b1` |
| [`documents/ergo-6.0.8-difficulty-serializer.descriptor`](documents/ergo-6.0.8-difficulty-serializer.descriptor) | ergo-6.0.8-difficulty-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4ccbb1abc5342dfc2a2c3008a2b5c7c191f49e4c4489c6de1bedcef5e228cc14` |
| [`documents/ergo-6.0.8-header-serializer.descriptor`](documents/ergo-6.0.8-header-serializer.descriptor) | ergo-6.0.8-header-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8a617ff22de7265b02147397e8742f1e59d2265cab44ee91e76fc7027bfc8ee9` |
| [`documents/ergo-6.0.8-header.descriptor`](documents/ergo-6.0.8-header.descriptor) | ergo-6.0.8-header | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a226a4cc80a31d8bc760e39496dab73483477871ef0624d37f499a92e2708698` |
| [`documents/ergo-6.0.8-headers-processor.descriptor`](documents/ergo-6.0.8-headers-processor.descriptor) | ergo-6.0.8-headers-processor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8a28685747de1160e724d1bbb620765a19cbdc11e67c6e383f4d2edeb5125b8f` |
| [`documents/ergo-6.0.8-mainnet-conf.descriptor`](documents/ergo-6.0.8-mainnet-conf.descriptor) | ergo-6.0.8-mainnet-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f48a85fda923cf90db76a63b6a72e5921d48bea365fb3337131aa97a866a9937` |
| [`documents/ergo-6.0.8-openapi.descriptor`](documents/ergo-6.0.8-openapi.descriptor) | ergo-6.0.8-openapi | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b3a804fb381b48189ceb6908e937823943c7b15589ba69d2fc5a313fe74cb588` |
| [`documents/ergo-eip-37.descriptor`](documents/ergo-eip-37.descriptor) | ergo-eip-37 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fafbab981369c5560bf35e739b807e3ce9ddd902a74ee72eaf0afd25f470bc63` |
| [`documents/ergo-eip-4.descriptor`](documents/ergo-eip-4.descriptor) | ergo-eip-4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a7e8f9f724208c0e654758d8da06be79aef66180f950f941c41a744609016f65` |
| [`documents/grpc-protocol-http2.descriptor`](documents/grpc-protocol-http2.descriptor) | grpc-protocol-http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1585f22457afab73dbfdc558727b312871a70e0630a4c8d923de6d925568b88d` |
| [`documents/grpc-status-codes.descriptor`](documents/grpc-status-codes.descriptor) | grpc-status-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a649cb19fda93ad42e2bc71176f8485b754a2f09e041d7378515428247b3dbe1` |
| [`documents/html-4.01.descriptor`](documents/html-4.01.descriptor) | html-4.01 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0a1a0e784188461a97264febbde8def0124975ba54d337a188fbf9e577f21551` |
| [`documents/html-5.2.descriptor`](documents/html-5.2.descriptor) | html-5.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0fd9e5db34624f43988be6ffa843903dddbf36b979df46e40879acd6dbc49ee8` |
| [`documents/intel-sdm-325462-093.descriptor`](documents/intel-sdm-325462-093.descriptor) | intel-sdm-325462-093 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a932fe935afaa53f7677ce5470277b90de0548444e6b55eeb9aa0841d6eb9093` |
| [`documents/iso-c99-n1256.descriptor`](documents/iso-c99-n1256.descriptor) | iso-c99-n1256 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:25af8df1270771933a5d75a60bd210cbcc6adc753e3e3bb9b703536da4608273` |
| [`documents/itu-r-tf-460-6.descriptor`](documents/itu-r-tf-460-6.descriptor) | itu-r-tf-460-6 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b12d3e9df014f256a95625349b917ea2606863867fc04aa9658ff051b7cb6f48` |
| [`documents/linux-6.12-arm64-booting.descriptor`](documents/linux-6.12-arm64-booting.descriptor) | linux-6.12-arm64-booting | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:993ef989a7a854e35764a822b5b654604f1db11e30ecd9f31c07d74b2d26a81f` |
| [`documents/linux-6.12-arm64-elf-hwcaps.descriptor`](documents/linux-6.12-arm64-elf-hwcaps.descriptor) | linux-6.12-arm64-elf-hwcaps | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:074d0e49e1521cd7fc68c7ef1e18e8a786b63a4baaac7bee7ff46d040a193b5c` |
| [`documents/linux-6.12-arm64-syscall-abis.descriptor`](documents/linux-6.12-arm64-syscall-abis.descriptor) | linux-6.12-arm64-syscall-abis | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:abc4d04eb30405e98966ad840b41ea37db77611102d8ab7548f7b92afa1bd1c7` |
| [`documents/linux-6.12-devices.descriptor`](documents/linux-6.12-devices.descriptor) | linux-6.12-devices | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b47b37fb5172c079eb08378f74860d09742a5e25a2279bc1552a1252655d2d00` |
| [`documents/linux-6.12-initramfs-buffer-format.descriptor`](documents/linux-6.12-initramfs-buffer-format.descriptor) | linux-6.12-initramfs-buffer-format | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fec367b72dc451225e1b15707706627b4c20ce7894bc8f1ea03130accb1f5c6b` |
| [`documents/linux-6.12-pci-ecam.descriptor`](documents/linux-6.12-pci-ecam.descriptor) | linux-6.12-pci-ecam | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:759dcd25ce6950de91c677ad11a198b3b8759df46e6cef04030d8d9b4909b7ec` |
| [`documents/linux-6.12-pci-regs.descriptor`](documents/linux-6.12-pci-regs.descriptor) | linux-6.12-pci-regs | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c93ec55e7a214c413e7c3b7fa3be324f4d4dbe3cca05fab7a77e99cb2071e2e6` |
| [`documents/linux-6.12-psci-binding.descriptor`](documents/linux-6.12-psci-binding.descriptor) | linux-6.12-psci-binding | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec0535f4d738435df994f65ff3a5632c3f401e503bdba9724c7e241df0f9f2d8` |
| [`documents/linux-6.12-syscall-64-table.descriptor`](documents/linux-6.12-syscall-64-table.descriptor) | linux-6.12-syscall-64-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:872de611508439a34fb4e311d141b64351cb2275e4f9e24c6598028ae1b14c93` |
| [`documents/linux-6.12-syscall-table.descriptor`](documents/linux-6.12-syscall-table.descriptor) | linux-6.12-syscall-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a9ebd0d6d549695d62e87ec4c761800787719bf7bffbcc13babe0e11272022e0` |
| [`documents/linux-6.12-x86-boot-protocol.descriptor`](documents/linux-6.12-x86-boot-protocol.descriptor) | linux-6.12-x86-boot-protocol | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1889821a676722a66818a5832929f76389e026192b73ebfa0e89c78880c3a79b` |
| [`documents/linux-6.12-x86-zero-page.descriptor`](documents/linux-6.12-x86-zero-page.descriptor) | linux-6.12-x86-zero-page | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d4b4ae8a574ff9a4fdb5c1e98339deb61631ce63c25e580b7758e634c6b1ada2` |
| [`documents/man-pages-6.10.descriptor`](documents/man-pages-6.10.descriptor) | man-pages-6.10 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:792994cbc0bbccdbec9fc10c59dc84871b28d55c2229b698b8c9ed8f84331a81` |
| [`documents/nist-fips-202.descriptor`](documents/nist-fips-202.descriptor) | nist-fips-202 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:585fbccfe948a3a3409ef501fa8d077b63026afedbb6a49e7d54fbad846a63b2` |
| [`documents/nist-fips-204.descriptor`](documents/nist-fips-204.descriptor) | nist-fips-204 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e07e81a991d0cf2fc54383904003c51c67e47452aa970de0d03c1a257767b926` |
| [`documents/observe-proto-observe-observe-checkpoint.descriptor`](documents/observe-proto-observe-observe-checkpoint.descriptor) | observe-proto-observe-observe-checkpoint, celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:592ddd82d9fb1e5f88bf25248d6c8b74eefd01f6b8d15b6dda2bee318b74bd24` |
| [`documents/openapi-3.0.2.descriptor`](documents/openapi-3.0.2.descriptor) | openapi-3.0.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6249e16d7560c03fda75ce05dd5e4e270f269f77b74fe4f05fdb19aeca9976ac` |
| [`documents/pdf-32000-1-2008.descriptor`](documents/pdf-32000-1-2008.descriptor) | pdf-32000-1-2008 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:334d348fcac1916114b5ff8d392d74bd37d3c0e5a87465fd4d85582dcc6a20c7` |
| [`documents/posix-2024-base-definitions-chapter-3.descriptor`](documents/posix-2024-base-definitions-chapter-3.descriptor) | posix-2024-base-definitions-chapter-3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd5fde8ccd1b78ea7fd3c973a4460567cfd4ebe7e5527674e736b8ababe2ae84` |
| [`documents/posix-2024-pax.descriptor`](documents/posix-2024-pax.descriptor) | posix-2024-pax | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b6048247682f527b79df0593323f3f4e1862c0406fb2a2554cce9998fe53e2b4` |
| [`documents/protobuf-dev-encoding-7712b0c3.descriptor`](documents/protobuf-dev-encoding-7712b0c3.descriptor) | protobuf-dev-encoding-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce3a9401059d67073b22c28dbe0c4da2d83da43aab730dc9afc5a9ecb97a0914` |
| [`documents/protobuf-dev-proto3-spec-7712b0c3.descriptor`](documents/protobuf-dev-proto3-spec-7712b0c3.descriptor) | protobuf-dev-proto3-spec-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d541035bb404364eeac229c912aa49070d6d2a6dd835cdc8614589d746a66327` |
| [`documents/restructuredtext-0.21.2.descriptor`](documents/restructuredtext-0.21.2.descriptor) | restructuredtext-0.21.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8af63bbe57b573920773d7e3370ba79520e5ba43d43aa40b03203ebef9791385` |
| [`documents/rfc-1034.descriptor`](documents/rfc-1034.descriptor) | rfc-1034 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:348dc608dfa37112cf2566c5ef94fa46ccecec79a8cdad050f6a2415a286ab59` |
| [`documents/rfc-1035.descriptor`](documents/rfc-1035.descriptor) | rfc-1035 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:72ca67b5aa14acd6c7c790c28f10abecf75038a7455a04588003e8b927f081ab` |
| [`documents/rfc-20.descriptor`](documents/rfc-20.descriptor) | rfc-20 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f13d7527bd9d823c5c121f680b69c9c1d7b2712e3fb6d25c3a32adf38737e586` |
| [`documents/rfc-2045.descriptor`](documents/rfc-2045.descriptor) | rfc-2045 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e62cecd36139748b408e287f0f3b43b835d2db4afae40e925615bd8918636675` |
| [`documents/rfc-3629.descriptor`](documents/rfc-3629.descriptor) | rfc-3629 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3e1a2a0a0c664b4e69ac6c511a9a09c602b64eb0078e0a53032a2cfa2a2f570b` |
| [`documents/rfc-3986.descriptor`](documents/rfc-3986.descriptor) | rfc-3986 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6470b4452c92c6356746a699daade2662b2ce2a77abc58cb9842824bb226e7b8` |
| [`documents/rfc-4648.descriptor`](documents/rfc-4648.descriptor) | rfc-4648 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e261ae05564b8d0bceece23cac28cfcf7d78e55f28af9c6c2fdcc3df9f4511a0` |
| [`documents/rfc-5234.descriptor`](documents/rfc-5234.descriptor) | rfc-5234 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2bc5470213894602ac970704b90eaf4cb9ef51f57b3d558456c6314a0847fec6` |
| [`documents/rfc-5280.descriptor`](documents/rfc-5280.descriptor) | rfc-5280 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9561994113b19be3f6dd44f2f16e4a5c8e59ecd77599bbc17a6fbc570f059fa9` |
| [`documents/rfc-5322.descriptor`](documents/rfc-5322.descriptor) | rfc-5322 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:185b376eb2bc0395c7f21396b9eda78ce6a769e30255c4f3522c7b191bca3b8c` |
| [`documents/rfc-5480.descriptor`](documents/rfc-5480.descriptor) | rfc-5480 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96d0e2e6105e53b3c366bd6cc900f406caa1da57b034c6ab4320744347bf124b` |
| [`documents/rfc-7301.descriptor`](documents/rfc-7301.descriptor) | rfc-7301 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:488fc0b5eaa0aba4eff281fa92b8e77e9b1bf38e3c10e03b77cc5be8a8fffbf3` |
| [`documents/rfc-7405.descriptor`](documents/rfc-7405.descriptor) | rfc-7405 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e968788f2420fe79987bd53cac0400a351ee6057a9600eec82f97423ae8e836` |
| [`documents/rfc-7541.descriptor`](documents/rfc-7541.descriptor) | rfc-7541 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b9880c35fbfff3ef111e7d30729b2934a96f92962686f4d07f7d28f917c0128e` |
| [`documents/rfc-768.descriptor`](documents/rfc-768.descriptor) | rfc-768 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c79072761aa63b7f41e5144e917b9f7fdd0f14228d878c96d64e5bfd6b739db6` |
| [`documents/rfc-7693.descriptor`](documents/rfc-7693.descriptor) | rfc-7693 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c05b4a9494f4ed1f37f3e706772e087878d43cebabcf22a509e8fdebb8b3033d` |
| [`documents/rfc-791.descriptor`](documents/rfc-791.descriptor) | rfc-791 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d1b66708d329553a61062ad7748801bfc83a654a13130a54f37b698a9565175c` |
| [`documents/rfc-8259.descriptor`](documents/rfc-8259.descriptor) | rfc-8259 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e78d653d5ea7c64efc8f76d388c078c5465e49103fb2db7bd2a59eb894ee973e` |
| [`documents/rfc-8446.descriptor`](documents/rfc-8446.descriptor) | rfc-8446 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4a9e0df7c6abca3cd8f6bdb5c48e41dffc33158666c8d5581d2a0ed6f06c5c83` |
| [`documents/rfc-8785.descriptor`](documents/rfc-8785.descriptor) | rfc-8785 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:71f31519673788a6f9c71ea280f6b4e64f70d01b70cfa4fb37a0a14ec9a700bb` |
| [`documents/rfc-9110.descriptor`](documents/rfc-9110.descriptor) | rfc-9110 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e1cf820c9568959f3eac3a80f41d1c7604abaa2570defd111537566cd16ee623` |
| [`documents/rfc-9112.descriptor`](documents/rfc-9112.descriptor) | rfc-9112 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2548edebca2a86b2cb1f3ed9d937c0b30f3e67e3228ca0856cb5ed8fe62f3c93` |
| [`documents/rfc-9113.descriptor`](documents/rfc-9113.descriptor) | rfc-9113 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8a0163a88b2a3b8315d628aaf6e0a2b7db838351b3cdb9b2a22b3beda73d4c54` |
| [`documents/rfc-9293.descriptor`](documents/rfc-9293.descriptor) | rfc-9293 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:046cab9533c5c770dbb27de5617788051f5d66a3d2b67d0897d7fc6f8c397e9b` |
| [`documents/sec1-v2.descriptor`](documents/sec1-v2.descriptor) | sec1-v2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6104dc607f4b80bae0243229f92f7f08c24d23e1a3ee3472e883fc912459323d` |
| [`documents/sec2-v2.descriptor`](documents/sec2-v2.descriptor) | sec2-v2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:77832657b6c5476e899a54e96e6a7c6eb7ffc38b075c93939239ecfcf33a649b` |
| [`documents/sigma-6.0.7-colls.descriptor`](documents/sigma-6.0.7-colls.descriptor) | sigma-6.0.7-colls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6e9f3564a34aaec5bde4e52b2b7ee6986e66f960f75b5cbc4876f1035f586189` |
| [`documents/sigma-6.0.7-constant-serializer.descriptor`](documents/sigma-6.0.7-constant-serializer.descriptor) | sigma-6.0.7-constant-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e7a8bb53f5108cd5a6061182e02ce4b6acb4af8ff5be8a70a06589e5a160a845` |
| [`documents/sigma-6.0.7-core-data-serializer.descriptor`](documents/sigma-6.0.7-core-data-serializer.descriptor) | sigma-6.0.7-core-data-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ae0dd127a03971de7ec607c8faf0d961f508f128d14c340a9a9da174fcb200f2` |
| [`documents/sigma-6.0.7-ergobox.descriptor`](documents/sigma-6.0.7-ergobox.descriptor) | sigma-6.0.7-ergobox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9aaaba48f0001fac22424ddca862956e7f8ea83684de49728904a3bee1a7da43` |
| [`documents/sigma-6.0.7-ergotree.descriptor`](documents/sigma-6.0.7-ergotree.descriptor) | sigma-6.0.7-ergotree | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:46a2b05091e10674c771d9dc9d8bfe4c9cee46a9664cadfcd9f441bbe7bdd7cc` |
| [`documents/sigma-6.0.7-group-element-serializer.descriptor`](documents/sigma-6.0.7-group-element-serializer.descriptor) | sigma-6.0.7-group-element-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d51b5aeb432cb68a6690518e3f21968cab2e9b1b169e6b64fb04ee37659a7173` |
| [`documents/sigma-6.0.7-sigma-boolean.descriptor`](documents/sigma-6.0.7-sigma-boolean.descriptor) | sigma-6.0.7-sigma-boolean | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e5579b4c50ed726b97ee58657d04f622bf14ac043a895733d619379be639f92` |
| [`documents/sigma-6.0.7-sigma-prop-codes.descriptor`](documents/sigma-6.0.7-sigma-prop-codes.descriptor) | sigma-6.0.7-sigma-prop-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:683355660c5935751f2ecf5ec99f108ad27d0a45fd28518110d8c838624cd39d` |
| [`documents/sigma-6.0.7-stype.descriptor`](documents/sigma-6.0.7-stype.descriptor) | sigma-6.0.7-stype | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fd33ae18a1b116ad37fa15058027e35844fac76315abd3c44389a8e46bc4c827` |
| [`documents/sigma-6.0.7-type-codes.descriptor`](documents/sigma-6.0.7-type-codes.descriptor) | sigma-6.0.7-type-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2798bd92913bc5194cf777fde1d00bc1e0f5e1c0b43eb77915cd4b0723f2a6d9` |
| [`documents/stone.descriptor`](documents/stone.descriptor) | stone | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48d32b7890f788cf6043451c2bdc3d03a323e1ebc3174d7263ad30fbdc82dfcf` |
| [`documents/tis-elf-1.2.descriptor`](documents/tis-elf-1.2.descriptor) | tis-elf-1.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e3e628bd002b9d4fd35fc35aea983ea760699d6244490c8d41b46daa20fa17f7` |
| [`documents/tor-rend-spec-v3-onion-addresses.descriptor`](documents/tor-rend-spec-v3-onion-addresses.descriptor) | tor-rend-spec-v3-onion-addresses | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7cc58e601dc31d587cc1da1449febb994ea32a40e8122431ae112bb6099b4a43` |
| [`documents/unicode-18.0.0-unicodedata.descriptor`](documents/unicode-18.0.0-unicodedata.descriptor) | unicode-18.0.0-unicodedata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eda434b8e0ad2b85fe6669d679545830ce15ff339e95a8534cb686c73d39fb98` |
| [`documents/usb-2.0-specification.descriptor`](documents/usb-2.0-specification.descriptor) | usb-2.0-specification | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f062e68c547d7ceed8b22f3557448589a0ab9baccaeed25d59fb1629cc73d4ca` |
| [`documents/virtio-1.3.descriptor`](documents/virtio-1.3.descriptor) | virtio-1.3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0a3a7b9250e8408c96bc40f9eb2bc87b83a474f04703fa90f7e99746229308c2` |
| [`documents/wg21-n4861.descriptor`](documents/wg21-n4861.descriptor) | wg21-n4861 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:934be1571313a128805c5d76a7a552db01e997b36da81478e410e0c7105bca61` |
| [`documents/yaml-1.2.2-spec-md.descriptor`](documents/yaml-1.2.2-spec-md.descriptor) | yaml-1.2.2-spec-md | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d623d15a890a96313389ea16ce26d099d4889e071f6865a4e9fe30b92be2c22` |
| [`documents/yaml-1.2.2.descriptor`](documents/yaml-1.2.2.descriptor) | yaml-1.2.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:67bdfeeb3c4b6b0558b1208397a453979ee3473122c5093867669b6709cbb9e1` |
| [`environment_formats/any.descriptor`](environment_formats/any.descriptor) | any, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7404ed652e9c35273e28cec49dac460ec015d232b29bbc84c8e0a525decf0198` |
| [`facts/architecture_resources/device-id.descriptor`](facts/architecture_resources/device-id.descriptor) | device-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1414fb16aecd905dee170c22cfb96ddcf4dca0728b0c5ab2c31bc24c8060776d` |
| [`facts/architecture_resources/device-links.descriptor`](facts/architecture_resources/device-links.descriptor) | device-links, nvlink | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:deb69fca3be838343d25e350cabcdc021bfaeee1a7852fb720fa10ea0e3df6d7` |
| [`facts/architecture_resources/device-place.descriptor`](facts/architecture_resources/device-place.descriptor) | device-place, location | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:099efd5dc67b8e8f32e17abc4455484352fa2c79a10d45970f43478d30f35ace` |
| [`facts/architecture_resources/pci-model.descriptor`](facts/architecture_resources/pci-model.descriptor) | pci-model, pci | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ca5df3b844bd9feb6ce830fd7e7ba15a99401349115534a3de02807e3a4d1b07` |
| [`facts/architecture_resources/usb-model.descriptor`](facts/architecture_resources/usb-model.descriptor) | usb-model, usb | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c65fd14b6220498d9791aadcb115b8b87b04f9764140b4a8a85f9003ed15e6a6` |
| [`facts/start_receipt/device-models.descriptor`](facts/start_receipt/device-models.descriptor) | device-models | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a49b7d2c2fcca1281945fff4e256aa223780eae11011dde397d31321af26065a` |
| [`facts/start_receipt/guest-kernel.descriptor`](facts/start_receipt/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d97b5b8989a47e2650d196c35ca8c9b3dfbdbb004aa1af550f5d3f9332508311` |
| [`facts/uri/address-expiry.descriptor`](facts/uri/address-expiry.descriptor) | address-expiry, expiry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f86d3398ef907f8895d7635c3fdb0103ed5064ee921f439488a4ca75480ae3ae` |
| [`fault_reasons/instance-hibernated-unannounced.descriptor`](fault_reasons/instance-hibernated-unannounced.descriptor) | instance-hibernated-unannounced, instance_hibernated_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b4bbe724ecd6f1e8774604a4f57be6e365cf0e425cca932a95dbfe7bf5265662` |
| [`fault_reasons/instance-stopped-unannounced.descriptor`](fault_reasons/instance-stopped-unannounced.descriptor) | instance-stopped-unannounced, instance_stopped_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b9bfe1ce9deca4976a8b1534f168a943bdd3bb5649827c3ea443d45a5d8727e6` |
| [`fault_reasons/killed-with-mu.descriptor`](fault_reasons/killed-with-mu.descriptor) | killed-with-mu, killed_with_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f40d0dfb161ffb4d5d37976283e38234641234e5be0c20b537e99236800a4ffc` |
| [`fault_reasons/maintenance-overcharged.descriptor`](fault_reasons/maintenance-overcharged.descriptor) | maintenance-overcharged, maintenance_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5178b58dc2305d26245ea6f1cb10213decd1fc17afddb50d1ab52966b60c100` |
| [`fault_reasons/maintenance-while-unreachable.descriptor`](fault_reasons/maintenance-while-unreachable.descriptor) | maintenance-while-unreachable, maintenance_while_unreachable | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7c3f73c7ca3c267dc6028865fc90e7aea6690145f536a40caca1d322de3976e1` |
| [`fault_reasons/statement-contradicts-receipt.descriptor`](fault_reasons/statement-contradicts-receipt.descriptor) | statement-contradicts-receipt, statement_contradicts_receipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9972712d64f0b49160a2a14982d7453055a96a5a54d2015b3936dc5c217fe77d` |
| [`fault_reasons/statement-inconsistent.descriptor`](fault_reasons/statement-inconsistent.descriptor) | statement-inconsistent, statement_inconsistent | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:60fb621e4d327c490e82581f8cf20bac4443aff25b4460001f62f2a3390a5224` |
| [`fault_reasons/statement-overcharged.descriptor`](fault_reasons/statement-overcharged.descriptor) | statement-overcharged, statement_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:94810cfaadee70480b546f8ad9d74c12ed812442967cb1b60d6bd475656cf8ac` |
| [`ledgers/bitcoin-mainnet.descriptor`](ledgers/bitcoin-mainnet.descriptor) | bitcoin-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7a9edab2bb870eed0e61249a98e9ecdfc9e1f43d7e7dd46e9a433a9324e5358d` |
| [`ledgers/bitcoin-regtest.descriptor`](ledgers/bitcoin-regtest.descriptor) | bitcoin-regtest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5ee1c40fe188c36bf32d037b5edeeb03ab2d3e9bcb5af6be37dd2a85c0acd718` |
| [`ledgers/bitcoin-signet.descriptor`](ledgers/bitcoin-signet.descriptor) | bitcoin-signet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:11f71ff5b5c54c2e82da49d1b203f0b25297fb8d75492b069d34c15651ae1773` |
| [`ledgers/bitcoin-testnet.descriptor`](ledgers/bitcoin-testnet.descriptor) | bitcoin-testnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8612c0dc6e952bc2b00f37acc41c938e201e08192acfaea9b6a5cb0639a01fbd` |
| [`ledgers/ergo-mainnet.descriptor`](ledgers/ergo-mainnet.descriptor) | ergo-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e38a49cb107c92f5994b2ccc2ecc2b07d46573d16f34fcd12cae04f1b46a365d` |
| [`lexicons/arithmetic.descriptor`](lexicons/arithmetic.descriptor) | lexicon, arithmetic | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1a5435032d13ccd1b144c08e49ab7c10b9595ee2116a0c74a79c493fb4aa5d50` |
| [`lexicons/bitcoin-core.descriptor`](lexicons/bitcoin-core.descriptor) | lexicon, bitcoin | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:20b22d2f1f142a71d753e59d98ab6b47e3894b52e738c4a70ef5e229f0b8e409` |
| [`lexicons/celaut-core.descriptor`](lexicons/celaut-core.descriptor) | lexicon, celaut | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:141e3da08716d24f5ac18e68d8b06f6a6b7ff824eb81f60c1583c8fdcf05c0e0` |
| [`lexicons/cpu-architecture.descriptor`](lexicons/cpu-architecture.descriptor) | lexicon, cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e033dc908d7d5f4fd265d647ec8b297c825d26338826b3ff33185cf3a6064675` |
| [`lexicons/cryptography.descriptor`](lexicons/cryptography.descriptor) | lexicon, cryptography | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4750f05ed6080d1932481e9aece5bc9adc2402fabe5afcb76616a43802f57aa8` |
| [`lexicons/ergo-sigma.descriptor`](lexicons/ergo-sigma.descriptor) | lexicon, ergo, sigma | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f9937b7a4b760852d0ea0146f38c939610560cbe9727d1f041f2f1bdaa1a0291` |
| [`lexicons/ledger-terms.descriptor`](lexicons/ledger-terms.descriptor) | lexicon, ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:53a999ac4151a9d212a8f3cb4de54c7ede783241fc10dbcaf8edae9b763f5fea` |
| [`lexicons/linux-abi.descriptor`](lexicons/linux-abi.descriptor) | lexicon, linux, busybox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1839e79f587d7348a06ea283b7c112a19adcd609f424368614d9885d362e00ad` |
| [`lexicons/protobuf-encoding.descriptor`](lexicons/protobuf-encoding.descriptor) | lexicon, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9aa873602416b317105210cb3a63a85ca05d9f9f440d07b48a3d1b33613840f7` |
| [`lexicons/rpc-serialization.descriptor`](lexicons/rpc-serialization.descriptor) | lexicon, rpc, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b8083cbe44675f02980493a87fd6e303a930b289b71eb89a7a3911bab05451a2` |
| [`lexicons/technical-english-core.descriptor`](lexicons/technical-english-core.descriptor) | lexicon | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9552e90bfbb171059c063549b0e6f41ba0af009869861d0666619decf78e8067` |
| [`lexicons/text-notation.descriptor`](lexicons/text-notation.descriptor) | lexicon, notation | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:637611226d475e961ff41595ead82e211d96cd685fa7d3ff6684340e10a7c3ff` |
| [`lexicons/web-formats.descriptor`](lexicons/web-formats.descriptor) | lexicon, web | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bffad9958531a566e84f2adaf6f7af21e9bdad64a7dd6f7bdb80c985a114aa0e` |
| [`limits/calls.descriptor`](limits/calls.descriptor) | calls, rate limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90ea118691333ab4700214a5b781242e764b3993c651fee0b0b2f0cce6b45b36` |
| [`limits/chat-message-bytes.descriptor`](limits/chat-message-bytes.descriptor) | chat-message-bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:875999e221f594b4c66d0020540d2f06e5109cae5894fef11e0d9f71d8c1caf7` |
| [`limits/chat-stored.descriptor`](limits/chat-stored.descriptor) | chat-stored | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f66d445d2935e82e765ececef05be371f6a3eacf54585b80c5df2b0a67dd5071` |
| [`limits/descendant-accounts.descriptor`](limits/descendant-accounts.descriptor) | descendant-accounts | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9702cd44ccf0e62504066f5778da86fd41c2299d4f8ad6d720065f2d6e5e9a97` |
| [`limits/descendant-depth.descriptor`](limits/descendant-depth.descriptor) | descendant-depth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e30b89eb4db5acdaa0e0bce529bbaaa5d7e5d98d6f5d193b93094ae269c3b06` |
| [`limits/hibernated-disk.descriptor`](limits/hibernated-disk.descriptor) | hibernated-disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b3f1f9a0f4cc05d510f81f2814a7716135a7234a3199d8e934626e455f4bd393` |
| [`limits/hibernated-instances.descriptor`](limits/hibernated-instances.descriptor) | hibernated-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d5256f01db35d7d397c0100de7e3db9783d88ab6d061ef48774b10f8e9e9fecc` |
| [`limits/network-bytes-per-day.descriptor`](limits/network-bytes-per-day.descriptor) | network-bytes-per-day | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f0ef39ffe1dd0404ff8ad0f6b9145c07d419f7ebc7489898fd851a693f7c7f94` |
| [`limits/network-rate.descriptor`](limits/network-rate.descriptor) | network-rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3572b9046eb1b7f99f9a837246a52135e311f3c2e5347a7219c6f030d7ea98e9` |
| [`limits/recursion-hops.descriptor`](limits/recursion-hops.descriptor) | recursion-hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:979428f36e84a5918f81282432db96ff7ae5091018139ee68c0114613e0272eb` |
| [`networks/all-addresses.descriptor`](networks/all-addresses.descriptor) | all-addresses, *, internet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90eeae811830bf360138131796eb412c0cfe7af64f29b81fbe349f88e339c8d1` |
| [`networks/celaut-instances.descriptor`](networks/celaut-instances.descriptor) | celaut-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:db0e66854200a8647946d589b8e1d2c10f7ae00d953f2cf2bb381456613a0483` |
| [`networks/host-name.descriptor`](networks/host-name.descriptor) | host-name, domain, dns | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d8ccfcc7ba6db422d066987b0542635ae6d83d3bb663cf94f3a48eaf7e98a187` |
| [`networks/proof-of-work.descriptor`](networks/proof-of-work.descriptor) | proof-of-work, pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ae207db5962bdd187c297c6373769faf58aaa7ebc4633cfa683eab271f133d45` |
| [`opinion_types/celaut-node-fault.descriptor`](opinion_types/celaut-node-fault.descriptor) | celaut-node-fault, fault report | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:17de0472a5ba1f25b19c6c94b4010dc65c5dfa96c778e5e9d33ee708c4db0706` |
| [`opinion_types/celaut-node-locator.descriptor`](opinion_types/celaut-node-locator.descriptor) | celaut-node-locator, locator, peer source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d37e9f1405561aaac4a36b2d7e7883124d4d0cb536f1f27039608946874d9a6` |
| [`opinion_types/celaut-node.descriptor`](opinion_types/celaut-node.descriptor) | celaut-node, node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f1be4d86e0ea08ca2b7eea156832ad040e80c47f830d07281e4598ad7450eb3d` |
| [`opinion_types/descriptor-subset.descriptor`](opinion_types/descriptor-subset.descriptor) | descriptor-subset, subset | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:75a5da9874989623fce255d6719076a0ab73e7f2e97e2e0cb1f107fa5b5890eb` |
| [`opinion_types/descriptor-synonym.descriptor`](opinion_types/descriptor-synonym.descriptor) | descriptor-synonym, synonym | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9476a5620a399004dae5d4a4984ab24d5b4e87578560b4f15053720ab68f6185` |
| [`opinion_types/plain-text.descriptor`](opinion_types/plain-text.descriptor) | plain-text, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5df22cbd24de2b70baaf9b34d0bd8583a361ef152bae261cf9535066a177d169` |
| [`policies/api_slot/access.descriptor`](policies/api_slot/access.descriptor) | access | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d9e3a2e1e4c6fc55248e420b70f745c6dd65ddd151e7f480bd2402e0a3b58e38` |
| [`policies/api_slot/tunnel_auth.descriptor`](policies/api_slot/tunnel_auth.descriptor) | tunnel_auth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b467e2528516c029271e32291241b1808ce32032ea968b01e5144581a7c5918f` |
| [`policies/api_slot/wake.descriptor`](policies/api_slot/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eaf7bde2892606ec550b7b081df065ea60ec707894e707d032720d92d07dfd1c` |
| [`policies/balance_statement_request/remaining-hops.descriptor`](policies/balance_statement_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:97a28f066bc1100523b119aa3c7f0a20c7a6e452ee88ca8251a3754026c5e167` |
| [`policies/configuration/device-selection.descriptor`](policies/configuration/device-selection.descriptor) | device-selection | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:88018dc7e89323f7b0e88ed11373c969da9704dd8da713a86f03dcc2fcd83c5b` |
| [`policies/container_init/config-file.descriptor`](policies/container_init/config-file.descriptor) | config-file, configuration file, __config__ | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b180b850aeeba7ccad46868e8042ab1e8b7d0ff13e0ed14f13b6eab51c09c32` |
| [`policies/container_init/guest-kernel.descriptor`](policies/container_init/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:407560b8b50ecb3cdc1071d39d1d14b2193e3a34e8afcbb3f4379aecda82064b` |
| [`policies/container_init/notice.descriptor`](policies/container_init/notice.descriptor) | notice, stop notice, hibernate notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:253825ef7abd0efeda3a3aac1dc915eb4d6f14977cc61b1f496d818cc89f5bac` |
| [`policies/device/attach.descriptor`](policies/device/attach.descriptor) | attach | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:64b012995718772568172a4eab6e0414ab5b090029ad7e1d3780a60691a664e6` |
| [`policies/device/bitstream.descriptor`](policies/device/bitstream.descriptor) | bitstream, fpga | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:04d64a18ff4087a076a7adb60967cbbf83f033ab9b684a4551ba58ff1a2e91fb` |
| [`policies/device/detach-notice.descriptor`](policies/device/detach-notice.descriptor) | detach-notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af96f760f7d409382af9f5d3a02d0a219df221a101afa29750147dbadc5eefc9` |
| [`policies/device/link.descriptor`](policies/device/link.descriptor) | link | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f9e2f896bd397f37246a058ff93eb39303d9bb36dc07902a670f47bfa7b37d7` |
| [`policies/filesystem_entry/share.descriptor`](policies/filesystem_entry/share.descriptor) | share | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:07117ba7554b410fca42aafc611d7336997e50311cef4a692a64d5f7fe231f08` |
| [`policies/filesystem_root/entry_metadata.descriptor`](policies/filesystem_root/entry_metadata.descriptor) | entry_metadata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1006d55faa55a0593437a246e758ed4a5e58c0790e3fb315d78948f048713631` |
| [`policies/filesystem_root/read_mode.descriptor`](policies/filesystem_root/read_mode.descriptor) | read_mode | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:56d4034ecbce4e4db274eb251131a8cc85e1598e65048d2fbd3572c2e76cbc4e` |
| [`policies/network/template.descriptor`](policies/network/template.descriptor) | template | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8ed6acb940bbfb8eb63a6eee395abb251206178a5b44954b4184f27acfdfa634` |
| [`policies/recursion_guard/remaining-hops.descriptor`](policies/recursion_guard/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:97a28f066bc1100523b119aa3c7f0a20c7a6e452ee88ca8251a3754026c5e167` |
| [`policies/tunnel_request/receipts.descriptor`](policies/tunnel_request/receipts.descriptor) | receipts, tunnel receipts, checkpoints | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fcee9b4b85dc8d09c090ea3d3021a91bc32763a47e2f38a40379dbfda15620e4` |
| [`policies/tunnel_request/remaining-hops.descriptor`](policies/tunnel_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:97a28f066bc1100523b119aa3c7f0a20c7a6e452ee88ca8251a3754026c5e167` |
| [`prices/node/build.descriptor`](prices/node/build.descriptor) | build, build_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5502dfd46c42dded88951f258ffb6530bb94e1beb6c53b49f6e06586831af890` |
| [`prices/node/cpu-time.descriptor`](prices/node/cpu-time.descriptor) | cpu-time, cpu_mu_per_vcpu_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd89f90d0dd6500d2311a124c72aa89f7db957727394982cb9c35f2ae6f6a2a9` |
| [`prices/node/device-time.descriptor`](prices/node/device-time.descriptor) | device-time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3df694969d9eb5f67d3577be73bd627b1fdcbee0559367af02e3fd8938c5c36c` |
| [`prices/node/disk-time.descriptor`](prices/node/disk-time.descriptor) | disk-time, disk_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dc317e32792f530801cadfc1737c5c36538cfff2616f6e3f89dd18e42f8aa9bc` |
| [`prices/node/kept-state.descriptor`](prices/node/kept-state.descriptor) | kept-state, hibernated disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6c4d31f0fc5c65dbcf312bc995f2c760251df11fb59ad323a1a93a37dac5dcfd` |
| [`prices/node/memory-time.descriptor`](prices/node/memory-time.descriptor) | memory-time, ram_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fdbeaddb373209150ac9f5abf01eee6811acc51b868c998cf16692354acf25a3` |
| [`prices/node/modify-resources.descriptor`](prices/node/modify-resources.descriptor) | modify-resources, modify_resources_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b20e584f7a9bc35398a9edd3f97cc69a7da2c77f9dcc84d267fe001430f8f542` |
| [`prices/node/network-bytes.descriptor`](prices/node/network-bytes.descriptor) | network-bytes, net_mu_per_gib | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:caf75705db462fca9c92785425babd93e1c534a4040282f0d81158c160c08024` |
| [`prices/node/statement-query.descriptor`](prices/node/statement-query.descriptor) | statement-query, statement_query_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3718018b13849e6fa35a050df619a640b352e6e56915aef6cdc6d06512a7203e` |
| [`prices/node/statement-row.descriptor`](prices/node/statement-row.descriptor) | statement-row, statement_row_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f74edf9e62ccb062f21a904111f93ac61a5f72acc5b07d4854156ddc01429196` |
| [`prices/node/tunnel-open.descriptor`](prices/node/tunnel-open.descriptor) | tunnel-open, tunnel_open_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5f204041cbb1869e562341a7f104e650a89ec02cc68cd1f043ad39f82bed8f86` |
| [`prices/service/call.descriptor`](prices/service/call.descriptor) | call, mu_per_call | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:512241ca5a94808ed89d3f3260bcbb786bc80503bfe63bc52205f11d1416de52` |
| [`prices/service/unlimited-hour.descriptor`](prices/service/unlimited-hour.descriptor) | unlimited-hour, mu_per_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e26d6316abcc13c5fe7e42c394b5097369a29d83578eb2ffe9ad63af92e4f6ac` |
| [`proof_of_work/blake2b-trailing-zeros.descriptor`](proof_of_work/blake2b-trailing-zeros.descriptor) | blake2b-trailing-zeros, blake2b | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:23a6a83e27887b56bf6afdc14a1d62ea7f880a7f7c1e40192f54a9fbeb93c4fb` |
| [`proof_of_work/leading-zero-bits.descriptor`](proof_of_work/leading-zero-bits.descriptor) | leading-zero-bits | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6050034a836f9f1c9d6a891cdc99f781c6888463e1a44d4352f552d105201e2f` |
| [`protocols/address/bee-rpc.descriptor`](protocols/address/bee-rpc.descriptor) | bee-rpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:197636e52334b610da75806e15a75130f26bbae7647a99a0aab1ff4f9b4ab952` |
| [`protocols/address/celaut-chat.descriptor`](protocols/address/celaut-chat.descriptor) | celaut-chat | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90e77d9d9e2e05c5ff2ac8a1756e709de7485f4d736b0e7e7c85040a6ff7ae41` |
| [`protocols/address/celaut-gateway.descriptor`](protocols/address/celaut-gateway.descriptor) | celaut-gateway | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:124448201c3b90e5de7465ce206b97b4f673886dfffa007128c7a5522792b420` |
| [`protocols/address/celaut-observe.descriptor`](protocols/address/celaut-observe.descriptor) | celaut-observe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a3cf53bde0eba7d17420cab27fbe91d0c584477f420d226455c0dc37480ff2cf` |
| [`protocols/address/ergo-p2p.descriptor`](protocols/address/ergo-p2p.descriptor) | ergo-p2p | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a6af100279f23ff4f57e4169ff0c882986d9bf8360f7cbd523e46bba7e3275ea` |
| [`protocols/address/ergo-rest.descriptor`](protocols/address/ergo-rest.descriptor) | ergo-rest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6de64883828258449f5c685a5d926999b3c527b9ec62c83d4cd8a0a3af0720dc` |
| [`protocols/address/grpc.descriptor`](protocols/address/grpc.descriptor) | grpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2ade29182bcb6846695a0a0b8947c89d6d78ff46f411e95ab2c46de814825cfb` |
| [`protocols/address/http2.descriptor`](protocols/address/http2.descriptor) | http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd11bc1572695c4471af8f734a3486220d679bb52facac16dd51ac6624474b35` |
| [`protocols/address/tcp.descriptor`](protocols/address/tcp.descriptor) | tcp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce4868258c0b8fbcc1f038d5b683ce4ff01383da1f0cc41484b88874716a6743` |
| [`protocols/address/tls.descriptor`](protocols/address/tls.descriptor) | tls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d9b3efa6d09e89f28adf66517ded56441ccd9d0aec5a236d78a85088184751b` |
| [`protocols/address/tor-onion-v3.descriptor`](protocols/address/tor-onion-v3.descriptor) | tor-onion-v3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ace57368b7922854997e2d52520c08564b3e5896c0c6b0ccbea453d82b55d895` |
| [`protocols/address/udp.descriptor`](protocols/address/udp.descriptor) | udp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35f2103c77466786b2443936213ff45f977a5bc135c1a7dc03c13c5c97db4b0e` |
| [`quantities/benchmarks/float-ops.descriptor`](quantities/benchmarks/float-ops.descriptor) | float-ops, flt_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8f1202934db5be75d39443972366c80af89b548e62513f44a7f1d4f9d525c4ef` |
| [`quantities/benchmarks/int-ops.descriptor`](quantities/benchmarks/int-ops.descriptor) | int-ops, int_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:55cbd6d64bb00e8b335627a4472c97eb7c1a6ce7cae80f6b8ca8e174c5b257a7` |
| [`quantities/benchmarks/memory-bandwidth-1gib.descriptor`](quantities/benchmarks/memory-bandwidth-1gib.descriptor) | memory-bandwidth-1gib, mem_bandwidth_1gib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c67311b62731a8d6f8fdcbf98b9c155016c7f39ee87937dd9370662690a13bff` |
| [`quantities/benchmarks/memory-bandwidth-256mib.descriptor`](quantities/benchmarks/memory-bandwidth-256mib.descriptor) | memory-bandwidth-256mib, mem_bandwidth_256mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9bc0af6062d2bcce4ba4e2e50bd6ebcc55cb496c52b693462bb088bb2cee5042` |
| [`quantities/benchmarks/memory-bandwidth-64mib.descriptor`](quantities/benchmarks/memory-bandwidth-64mib.descriptor) | memory-bandwidth-64mib, mem_bandwidth_64mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8915b921ed895c20c74c567003686d3ae70a589094ee94bb0010f4feb43738b3` |
| [`quantities/benchmarks/sha256-hashes.descriptor`](quantities/benchmarks/sha256-hashes.descriptor) | sha256-hashes, sha256_hashes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:29aeea8471852431f3fe939273360a12e3cbb505d9002d6e97bcfea30b99552d` |
| [`quantities/resources/cpu.descriptor`](quantities/resources/cpu.descriptor) | cpu, vcpu, cores | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e3da91f08e8b168564c2d69c89987b462817b575247fd35b55dc0f3bf721b836` |
| [`quantities/resources/device-memory.descriptor`](quantities/resources/device-memory.descriptor) | device-memory, vram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f809cff4449cb7ad71c2522a205a68c62acec1ca209cdeddfd197f99c807898` |
| [`quantities/resources/disk.descriptor`](quantities/resources/disk.descriptor) | disk, disk space, root filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a6d068bfee829b07b681adca8ff5463512c36664947191e1990f14d969afc0dc` |
| [`quantities/resources/memory.descriptor`](quantities/resources/memory.descriptor) | memory, ram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:66620d780a74d87640028d8569cfb3133a9bffe5308436b7e7c1eb0e53e30c4d` |
| [`schemas/celaut.Amount.descriptor`](schemas/celaut.Amount.descriptor) | celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fb369837d14a055bb30f714d6c244d852d871fd237c2ad611137b62014ac7897` |
| [`schemas/celaut.ArchitectureResources.descriptor`](schemas/celaut.ArchitectureResources.descriptor) | celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f18a1ee632d6659db9948d2722da67b972ed660181ac827851a4cd010cd7700` |
| [`schemas/celaut.BalanceMovement.descriptor`](schemas/celaut.BalanceMovement.descriptor) | celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c7b4eaac2b550134f97724a92bf162420968d1ef1e103d854e9cfd6a03c4e97` |
| [`schemas/celaut.BalanceStatement.descriptor`](schemas/celaut.BalanceStatement.descriptor) | celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c680bb50f29b4282d46f2cc6d97454683bae02c63902a46e59e1e7624a461be` |
| [`schemas/celaut.BytesKeyValue.descriptor`](schemas/celaut.BytesKeyValue.descriptor) | celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bbe6efbe66513acc567173ec74ee27699e3fa4ff5b969d5223407c02616c202f` |
| [`schemas/celaut.Client.descriptor`](schemas/celaut.Client.descriptor) | celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d53da5b2822984ce203e2dd02adcd0e3a939326350648bcb64866313bf07437d` |
| [`schemas/celaut.Contract.descriptor`](schemas/celaut.Contract.descriptor) | celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f982bad3b6b7dc6257f6b039656b62c7e194c835680d83f909ea80d91fc1cccd` |
| [`schemas/celaut.ContractRate.descriptor`](schemas/celaut.ContractRate.descriptor) | celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c880729231b83601f43398870921217a76630011ac9bc8ef56b0a915c419241` |
| [`schemas/celaut.Descriptor.descriptor`](schemas/celaut.Descriptor.descriptor) | celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2fef7081419102dee83872ccd7f51ed64d3d673171a10a09f8c6e051e2b010bd` |
| [`schemas/celaut.DescriptorKeyValue.descriptor`](schemas/celaut.DescriptorKeyValue.descriptor) | celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3c391e956192b353ce28239d670340c88f4d97753bfbc6c50e8f20f02e0ad4e0` |
| [`schemas/celaut.Device.descriptor`](schemas/celaut.Device.descriptor) | celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0fc5a3aa93cf07dcd0df936805d2cb85d4c11fa1227c2130d079c035092f9b84` |
| [`schemas/celaut.EstimatedCost.descriptor`](schemas/celaut.EstimatedCost.descriptor) | celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8fa7cc04629d52fd9fe1af2daa9c9483724c5a99fa7dea3d2679c7594c4d884f` |
| [`schemas/celaut.EventChain.descriptor`](schemas/celaut.EventChain.descriptor) | celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a3f62f6984931a87e7478fc913574d3af4a334b281a12e7466ee10cbacc6c430` |
| [`schemas/celaut.FormalPart.descriptor`](schemas/celaut.FormalPart.descriptor) | celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02aa32d3e919b00968f0a5704e9c78210ce8e54ccfa0a3a58a98a384393dd897` |
| [`schemas/celaut.Hash.descriptor`](schemas/celaut.Hash.descriptor) | celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19f9c6e668c27aa4729746bdf28952c75496ddd854d4cff5efbedcbcf9beee14` |
| [`schemas/celaut.Layer.descriptor`](schemas/celaut.Layer.descriptor) | celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:39f6ea6469dc83e2c96d8d47e1bcc7dbf491fd3e5d9fed63e826e766ab08a1a8` |
| [`schemas/celaut.Limit.descriptor`](schemas/celaut.Limit.descriptor) | celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9021a246327c3752a46b0aa9d818f7e4af06505c559ce80d8c3212e5ebf3d940` |
| [`schemas/celaut.Peer.descriptor`](schemas/celaut.Peer.descriptor) | celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:841e687bb2aa691c9b56aa7abe8496f1a02f812bfb624221299ed88a9637b11a` |
| [`schemas/celaut.Policy.descriptor`](schemas/celaut.Policy.descriptor) | celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:802bafba8c09c2a710d125ded800c8de50cebde2834fba4539a1d0b00b40ffa1` |
| [`schemas/celaut.Quantity.descriptor`](schemas/celaut.Quantity.descriptor) | celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5a4e7c6d33be3aeee15228150dee4e2b92655b4c1d5081b658b69a49eb141a54` |
| [`schemas/celaut.Rate.descriptor`](schemas/celaut.Rate.descriptor) | celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ecec4665f626c0ddbdb3aaf28aca469742c0e313ab8e9455a9d836ba61041704` |
| [`schemas/celaut.ReputationOpinion.descriptor`](schemas/celaut.ReputationOpinion.descriptor) | celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f8d6af1dfc2fc238822682a834136566b9e0b25fa450a0702aa251409643d055` |
| [`schemas/celaut.ReputationProof.descriptor`](schemas/celaut.ReputationProof.descriptor) | celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e6585b9b2ab9d7c85467338bcc783138cd09416ecd9229cdd9053e12fbe85fc` |
| [`schemas/celaut.Service.Api.Slot.descriptor`](schemas/celaut.Service.Api.Slot.descriptor) | celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b30f4b1cea9d6fe43e819a91f537befc5d9b9146ab06b7501dd3dac08f2e3ada` |
| [`schemas/celaut.Service.Api.descriptor`](schemas/celaut.Service.Api.descriptor) | celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a2808c0a3e6bd3411dd13747589e91854b146967495eab4229b218e6b6d07887` |
| [`schemas/celaut.Service.Container.Init.descriptor`](schemas/celaut.Service.Container.Init.descriptor) | celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:11a473d46fcbc8605f99886b608a73a7dbbe166bbc7b37f50c03a5e9b2e55bd8` |
| [`schemas/celaut.Service.Container.Resources.descriptor`](schemas/celaut.Service.Container.Resources.descriptor) | celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fe7805d58718f55f4e2fcb2cb7e202a20254499a2be3b108771e2d7dffdd1f9e` |
| [`schemas/celaut.Service.Container.descriptor`](schemas/celaut.Service.Container.descriptor) | celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a1365e64146e6757fb05e8b4ad6a9fd65cde55b1a807739d93f74f0674898368` |
| [`schemas/celaut.Service.Network.descriptor`](schemas/celaut.Service.Network.descriptor) | celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b4998111e0fcc09aa3688b58c742bf5992a78db32a337a058ffdab6317cab635` |
| [`schemas/celaut.Service.descriptor`](schemas/celaut.Service.descriptor) | celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:674a2c57ed8a67dd2462f11185d32c5d2a110d2e369268a4bdabe1b4d0c94bea` |
| [`schemas/celaut.Signed.descriptor`](schemas/celaut.Signed.descriptor) | celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:76b2f66301617bb96ef3bc6d7235aadbecaa9067e98fe56546b0ac51eda97706` |
| [`schemas/celaut.StartReceipt.descriptor`](schemas/celaut.StartReceipt.descriptor) | celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9ab99d0250924e98e832ae18cd789cc7eb735cf89af250967f890d17f17b03d8` |
| [`schemas/celaut.TunnelCheckpoint.descriptor`](schemas/celaut.TunnelCheckpoint.descriptor) | celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:54a402f804e3080619042bd358d85a28795e0bc7ca9f3e3a507bd8a9c8d11ef3` |
| [`schemas/celaut.Uri.descriptor`](schemas/celaut.Uri.descriptor) | celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cd04435d552a4c7073185919986c3edb3bd23f81d2235fc630aebaa437636e58` |
| [`schemas/celaut.chat.ChatEntry.descriptor`](schemas/celaut.chat.ChatEntry.descriptor) | celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7347d0ed274fe7c802a8a7475fa38ca165ee6b0a0233eb2b51d29dfa8c8c0246` |
| [`schemas/celaut.observe.ObserveCheckpoint.descriptor`](schemas/celaut.observe.ObserveCheckpoint.descriptor) | celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:da5822e4bfa1f0a65384881a50ca68734032dd85486074cd0a5ea1a8c385f16d` |
| [`signatures/schemes/ed25519.descriptor`](signatures/schemes/ed25519.descriptor) | ed25519 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5266fe4679fadcbb81a3477f1df90585a7e1285d1c2235e0e4ff7ba8554f4a09` |
| [`signatures/schemes/ml-dsa-87.descriptor`](signatures/schemes/ml-dsa-87.descriptor) | ml-dsa-87, ml-dsa, fips-204, dilithium | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9cfe3a02c35fbef6a7e73d865da3880222277527deb75530bd32a1eb1f6b3b58` |
| [`terms/conditions/closed-growth.descriptor`](terms/conditions/closed-growth.descriptor) | closed-growth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8feab62c5f1c79827e384c0faccb967f41e85c3bcca4eb391fe64a74c63e7154` |
| [`terms/conditions/disk-over-at-most.descriptor`](terms/conditions/disk-over-at-most.descriptor) | disk-over-at-most | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dc09993b4255ae5cb80769c7cc00d908c3447141c98d4857cb514dbc21d74731` |
| [`terms/conditions/hibernated-reclaim.descriptor`](terms/conditions/hibernated-reclaim.descriptor) | hibernated-reclaim | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3adaf7f80d43ff9c9c19b8ca352fbd2d6b0f92f88f264b4b7daac53618a6bf94` |
| [`terms/conditions/on-close.descriptor`](terms/conditions/on-close.descriptor) | on-close, on_close | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bd185a82c86ae0d71469e945ef2805c2411e830f01b2b10abc6157c4f96603df` |
| [`terms/conditions/scarcity-curve.descriptor`](terms/conditions/scarcity-curve.descriptor) | scarcity-curve, scarcity_curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e8495ab9e7290ff21db481bd39d7a23eb062ce096cb26b877253e82dcc1d84c` |
| [`terms/conditions/schedule.descriptor`](terms/conditions/schedule.descriptor) | schedule, activity window | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:356d0334e216d3d4ea87bacdf40bd9034543a70f60321210dd9b4c1dc6c76d2c` |
| [`terms/promises/device-wipe.descriptor`](terms/promises/device-wipe.descriptor) | device-wipe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fde2c869bd3e2d6cf8360ff63a9c6356bd040be032c464f3fc910886ca26cf6c` |
| [`terms/promises/free-below-load.descriptor`](terms/promises/free-below-load.descriptor) | free-below-load, free_while_scarcity_below | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c3986d68729a70c49d5ea82170fe46f9ca00e9ef785705c27c4fd51a2f6f7828` |
| [`terms/promises/hibernated-grace.descriptor`](terms/promises/hibernated-grace.descriptor) | hibernated-grace, suspended_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b3b83fd60496b20896f3598fa9bdadc36dcc7876bc13e6f7d6de14d8a990d35f` |
| [`terms/promises/launch-load.descriptor`](terms/promises/launch-load.descriptor) | launch-load, launch_scarcity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4c946b8257d6f090762d4627c79a3dec1813fdcb24fed158d1af72b2a9672418` |
| [`terms/promises/new-client-credit.descriptor`](terms/promises/new-client-credit.descriptor) | new-client-credit, credit_mu_per_new_client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:41bff71df2ccc1014516c9dec7d0c3d566889e2375c973f06ff80db019ea25f8` |
| [`terms/promises/price-bound.descriptor`](terms/promises/price-bound.descriptor) | price-bound, price_bounded, price_volatility | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f1443032abbca8bdcf9664a15aeec6e28de06f18727ed62a73fc6b33abfb1813` |
| [`terms/promises/scarcity-max.descriptor`](terms/promises/scarcity-max.descriptor) | scarcity-max, scarcity_max_multiplier | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7a6bdfacb17cbd741ff8c0d85bee08f74ed1045522a6d60f6bd26e3f83bd025e` |
| [`terms/promises/share-cost.descriptor`](terms/promises/share-cost.descriptor) | share-cost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:465448264a5101dedb80995a255ba18f83ac224dff32bb173a280afbaf8b18d5` |
| [`terms/promises/share-lifetime.descriptor`](terms/promises/share-lifetime.descriptor) | share-lifetime | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:93e351aaae2e5c4f3cd45ac07851cc033f30505a525e7c1e1a7d4a1fffe4a23f` |
| [`terms/promises/statement-retention.descriptor`](terms/promises/statement-retention.descriptor) | statement-retention, retention_days | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a2b35116ed15b9d89ce8adb7bb006fcf163fb27bb03211e644343f9414a1f52c` |
| [`terms/promises/stop-notice.descriptor`](terms/promises/stop-notice.descriptor) | stop-notice, stop_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d48b850cfc480bbff28b4408dbb83fc7669c58d39148a79be70658aa698a7978` |
| [`terms/promises/wake-failure-grace.descriptor`](terms/promises/wake-failure-grace.descriptor) | wake-failure-grace, revive_failure_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec8661ff45659c051a2524859859e7346a5aff5ebf46342ce197a8aaeb623970` |

<!-- END GENERATED -->

## 2. The descriptors to write

Each item is a descriptor that nodo needs: a thing that it implements today and must
expose in its interface or check in a service, or a thing that the contract needs.
"Today" gives where nodo implements it now (with the old `celaut_pb2`), and how it
names it: a tag, a key of the configuration, a key of `service.json`, or a formal that
the code builds with `component_formal` and that has no file yet. "New" is a thing that
nodo does not implement yet. The column "Name" is a proposal. When you write a file,
remove its row here.

### `architectures/devices/`

| Name | Today | Notes |
| --- | --- | --- |
| a family of GPUs, one for each compute capability | New. PR #649 (not merged) uses tags `pci:<vendor>:<device>+<alg>:<hash>`. `GetResourceAvailability` refuses every device (`src/gateway/iterables/resource_availability_iterable.py:52-66`). | One descriptor for each member of the family (for example one for each CUDA compute capability, or each ROCm `gfx` target). PR #649 writes the families that it can attach and test. |

### `quantities/resources/`

| Name | Value / unit | Today | Notes |
| --- | --- | --- | --- |
| (`blkio_weight`) | weight | packed, not enforced (`hotplug.py:107`) | Do not write it: nodo does not enforce it. |

### `quantities/benchmarks/`

| Name | Value / unit | Today | Notes |
| --- | --- | --- | --- |
| the percentiles to support | | New | For a score that must be stable. |

### `policies/container_init/`

| Name | Value | Today | Notes |
| --- | --- | --- | --- |
| `resume` | how a process continues after a wake | No setting: a wake starts the entrypoint on the kept disk, with no memory snapshot (`src/manager/manager.py:1376-1399`) | Q1.2. The default needs no setting. Write one only for another way. |

### `prices/node/`

All are keys of the old `Peer.rates` today (`src/utils/cost_functions/general_cost_functions.py:23-43`), with no
formal. The configuration is in MU for each hour, and the announcement for each second
(`hour // 3600`, so the announced figure is truncated).

| Name | Of / base | Today |
| --- | --- | --- |
| `connection-open` | one connection | New: listed before, but no code |

### `limits/`

nodo enforces these today with keys of its configuration, and announces none
(`Peer.limits` is never written). Write a descriptor only for a limit that a caller
must know.

| Name | Per | Today |
| --- | --- | --- |
| `reputation-pull-calls`, `reputation-pull-bytes`, `reputation-push-calls`, `reputation-push-bytes` (one client); `reputation-pull-calls-all`, `reputation-push-calls-all` (all); `reputation-proofs-per-answer` | in the formal, as in `calls` | `reputation.PULL_*`, `PUSH_*`, `MAX_OFFCHAIN_*_PER_RESPONSE`. Follow `calls`: the formal gives what is counted and `per`; the scope is the window in seconds (empty for `reputation-proofs-per-answer`). Low priority. |

### `networks/`

| Name | Value | Today | Notes |
| --- | --- | --- | --- |
| (ledger with no addresses) | | tag `bitcoin` (`networks.py:149`) | It resolves to no peers: check if it is still necessary. |

### `dependency_sources/`

| Name | Value | Today |
| --- | --- | --- |
| `registry` | the location of a registry | New. Today the node gets a service from its registry, from `StartService`, from its peers (`GetService`) and from the source-application core service (`src/core_services/source_application.py`); none is a source of a dependency. |

### `protocols/address/`

The code builds the formals of the layers with `component_formal`
(`src/identity/transport_stack.py`). The files of part 1 are the contract: the code
reads them.

| Name | Today | Notes |
| --- | --- | --- |
| `celaut-observe`, `celaut-chat` | Today Chat and Observe are RPCs inside the gateway layer | Each one is a branch of the tree with its own formal (REASON 2.8). |

### `protocols/node_gateway/`

| Name | Today | Notes |
| --- | --- | --- |
| one formal for each group of RPCs that a service uses (resources, dependencies, statements, ...) | The packer writes the full gateway stack if `service.json` has `uses_gateway: true` (`src/packers/zip_with_dockerfile.py:635-648`). The node checks the tag `celaut-gateway` only (`src/virtualizers/microvm/rootfs.py:445-459`). | S6.5. The subset check is a TODO in `rootfs.py:451-457`. |

### `contracts/payment/`

| Name | Today | Notes |
| --- | --- | --- |
| `simulated` | `src/payment_system/contracts/simulator/interface.py:11-24` | For tests only. Write it only if a test needs the file. |

### `ledgers/`

None. A reputation proof uses the ledger `ergo-mainnet` (the network only), and the
protocol `contracts/reputation/ergo-reputation-proof` (part 1).

### `signatures/schemes/`

Low priority: the API of a verifier of signatures, only for a node that verifies a peer
through a service (REASON 1.7). A client that uses a registry gets the API from the
objective.

### `schemas/`

| Name | Today | Notes |
| --- | --- | --- |
| the documents of the source files | `src/identity/protocol_schema.py:109` writes lines of structure (`schema.<name>=<num>:<cardinality>:<type>,...`) | Documents of `documents/`: `celaut.proto`, `buffer.proto`, the files of `extensions/`, the specification of the language of protobuf version 3 and of its encoding, and the specification of ASD-STE100 (`prose-language`). The script `contract/scripts/schemas.py` writes the extracts of the source files (`schemas/REASON.md`). |
| `service` | New | For `Service.schema`. |
| `peer`, `estimated-cost`, `start-receipt`, `tunnel-checkpoint`, `balance-statement`, `reputation-proof`, `client`, `observe-checkpoint` | Today each signed type has a text prefix (`celaut-price-offer:`, `celaut-execution-receipt:`, ...; `node_identity.py:63-91`) | One for each signed type, for `Signed.Body.context`. |
| chat entry | prefix `celaut-chat-signature:` | The contract has no type for it yet. |
