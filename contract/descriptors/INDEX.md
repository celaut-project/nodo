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
| [`architectures/linux-amd64.descriptor`](architectures/linux-amd64.descriptor) | linux-amd64, linux/amd64, amd64, x86_64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5b6d0f7784213a5ef7fb0c4801e9b6bab840cd5360fd116e83843adab97b666a` |
| [`architectures/linux-arm64-any-page.descriptor`](architectures/linux-arm64-any-page.descriptor) | linux-arm64-any-page, linux/arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:75f959a7231803a96258e2fd434aafa8d277b9c14163528891dd10e6f1ca9f4a` |
| [`architectures/linux-arm64.descriptor`](architectures/linux-arm64.descriptor) | linux-arm64, linux/arm64, arm64, aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c136bb589e792e7410f95a27a723333987fc296d661fbf3ad0742905d1640789` |
| [`balance_movements/build.descriptor`](balance_movements/build.descriptor) | build | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8df8b8c7dceba00344abd262eb0fc925bd32c644a4ea0c8d67cd69cd27ccdad8` |
| [`balance_movements/child-bound.descriptor`](balance_movements/child-bound.descriptor) | child-bound, child bound | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c8a607854cfdcd55af2417ca3a57e4f14ca318f2c91cf427b5b3d0c4f36511cd` |
| [`balance_movements/child-start.descriptor`](balance_movements/child-start.descriptor) | child-start, child start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:41fa124484f888c74f5d5eae58c13bad7f4c9ebf83c8f993cd2f5b979af6ede5` |
| [`balance_movements/credit.descriptor`](balance_movements/credit.descriptor) | credit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e353491363c728a16cd43953e08e793e8f4859fc3039c72ec26d5b9403a0a769` |
| [`balance_movements/debit.descriptor`](balance_movements/debit.descriptor) | debit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c957617ec8a7a1817c4df52054fcc5713ede36ee0240fccf4fc28daa750088ff` |
| [`balance_movements/deposit.descriptor`](balance_movements/deposit.descriptor) | deposit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4eb756ab1fee389ee494350b8c6b2feb637e24d8c9ba4b15922461d53d505717` |
| [`balance_movements/hibernate.descriptor`](balance_movements/hibernate.descriptor) | hibernate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5566633e32773abb4239ea2ecea95beb81a5207cbe4b10cd236ed64c2c6cff0b` |
| [`balance_movements/maintenance.descriptor`](balance_movements/maintenance.descriptor) | maintenance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:680423410f7b4a12474bbf5ea8516f133f539b7d71c525f1753c68332585726a` |
| [`balance_movements/refund.descriptor`](balance_movements/refund.descriptor) | refund | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:920f4aeca06d3e722d86954db65c35c907c6776c07fbf1d28f2661f1699abbb0` |
| [`balance_movements/resource-change.descriptor`](balance_movements/resource-change.descriptor) | resource-change, resource change | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9bea0dff603644c273b947d0d7c581ed804158da29bdcf59b37d502468700c88` |
| [`balance_movements/start.descriptor`](balance_movements/start.descriptor) | start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0908dee14595315c95054adf8586c206fc0dbb322c2e806209057255f05de00f` |
| [`balance_movements/statement-query.descriptor`](balance_movements/statement-query.descriptor) | statement-query, statement query | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73ace26a3f8f25d4bc6ee8fa41d89f78aace5431c542825673587fbeaabf6cad` |
| [`balance_movements/stop.descriptor`](balance_movements/stop.descriptor) | stop | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6108012cb4bbb048e31af79b7aafda70a94ebce451b4cedf0656c3d339c9274e` |
| [`balance_movements/top-up.descriptor`](balance_movements/top-up.descriptor) | top-up, top up | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5860ef9b0e8701049f81839b1256c8626b51a22df6db34e776253048dea5781c` |
| [`balance_movements/tunnel.descriptor`](balance_movements/tunnel.descriptor) | tunnel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:28240da6fb04bfb3aa3686fd720a1ed1b82fea6ada4fedbad9e9947b024ab8e2` |
| [`balance_movements/wake.descriptor`](balance_movements/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0e4e14ff04d3d8cf8be639e16d05d004e00d1fe4c7f93bb9a0371e932873a616` |
| [`balance_movements/withdrawal.descriptor`](balance_movements/withdrawal.descriptor) | withdrawal | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:39715e9d0ab55e2b17cae4e75631de7a943d4295d809e21a6f0a385abaadacad` |
| [`classes/architecture.descriptor`](classes/architecture.descriptor) | architecture, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f265e43d0fd7b02ae39d1591afae9256f643a25f87ac2920b4f76a165ffcfdf0` |
| [`classes/benchmark.descriptor`](classes/benchmark.descriptor) | benchmark, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:60dc5e86f3532db697f0628af0e403fa64d09be8795af47934ecf844f7f321f1` |
| [`classes/concept.descriptor`](classes/concept.descriptor) | concept, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf7cb7931d4c9f6ac39adea5598f68ff46b63c7ae37c69e44545f24a0b8afd2d` |
| [`classes/condition.descriptor`](classes/condition.descriptor) | condition, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b15ff25609d9f68b918f7c8197d7e2ba8e49b53e4d87222ecd15af6d51a7d4c4` |
| [`classes/domain.descriptor`](classes/domain.descriptor) | domain, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2859661dc127d918359cad8f503e92d806317e31e1b347ff90a89dce076246cf` |
| [`classes/fact.descriptor`](classes/fact.descriptor) | fact, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ee33acd8fdced2e22a1ec289015eb4570c6954bcd1d48326b73fa041bc6aff9c` |
| [`classes/fault-reason.descriptor`](classes/fault-reason.descriptor) | fault-reason, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3ce1b9b617c2cf62b1fa20966ba22b33e50e1f24150db763cf0aef0ebd6749c4` |
| [`classes/format.descriptor`](classes/format.descriptor) | format, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c880a44ed52203a22647aa2663e30ded117c8ac2f64d179fb9ce2f61c979068a` |
| [`classes/layer.descriptor`](classes/layer.descriptor) | layer, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:01be02fca993420a00f8ee5c5db6e5eeec1b18f27c8332c9dbc63f851c2b6b62` |
| [`classes/ledger.descriptor`](classes/ledger.descriptor) | ledger, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2fbb4b03bcd702bb13406300e48e7ac8affc0a6c842dfd61991e45bcf5c44720` |
| [`classes/lexicon.descriptor`](classes/lexicon.descriptor) | lexicon, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8bb3ee4550ba0fe55e5f3e32e1ba3501e438120a84dcc70e3bad2de703918b3f` |
| [`classes/limit.descriptor`](classes/limit.descriptor) | limit, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6c0a9276d39aace7fef3ca83c93e57a7665c835e6d6782cdd3d2456556a05d16` |
| [`classes/movement-kind.descriptor`](classes/movement-kind.descriptor) | movement-kind, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:33291966ff5251e87f3d53b1176b89282832d4d2c046dbb2f2f25ad2c21294ec` |
| [`classes/opinion-type.descriptor`](classes/opinion-type.descriptor) | opinion-type, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:94085d9d00e2bd10d1d01b5563aad52fd1acddc38c4d99f219d18002aa839bc9` |
| [`classes/payment-protocol.descriptor`](classes/payment-protocol.descriptor) | payment-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a2f2738748e2127f3c3940774f72f49fed8853c0d4400d6a9affd15f1589daa0` |
| [`classes/promise.descriptor`](classes/promise.descriptor) | promise, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e573155c8bd828e3b45b8857648753f3c2b31fef0dee7913fb648d845ce541f3` |
| [`classes/proof-of-work.descriptor`](classes/proof-of-work.descriptor) | proof-of-work, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bec47deb62939711f6a57e6252a0b38027850f45ade4ddcf4dea9f56aaa4924b` |
| [`classes/rate.descriptor`](classes/rate.descriptor) | rate, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f474fa8dae65e4913cc0c5648a21fdafa7b12518eea1b013b06ffc2e0aca9ec2` |
| [`classes/reputation-protocol.descriptor`](classes/reputation-protocol.descriptor) | reputation-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c2b4aecf0878f7d163aec8e1412e04ceb2fde779beb3a18948f1d1a3f73b9e0c` |
| [`classes/resource.descriptor`](classes/resource.descriptor) | resource, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6a9e577da2deafe5cf79e9cea5def1a5bd38f008ff64d283c4cb90cea0f32b18` |
| [`classes/schema.descriptor`](classes/schema.descriptor) | schema, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:72cd2eafe51fd37cd30db720562dd8ad8af91739959f08e0e0bde8866ea61c20` |
| [`classes/setting.descriptor`](classes/setting.descriptor) | setting, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b47f598b48b4490e6140a3c285bcf3f3a3f23e40dd05751ac408da8e68011b2c` |
| [`classes/signature-scheme.descriptor`](classes/signature-scheme.descriptor) | signature-scheme, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:226b67176a3fde13680f61b00b6067005ff7dec2453a0a5deb92f7a4917e873e` |
| [`classes/source.descriptor`](classes/source.descriptor) | source, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ac46b90b5136e014724512e957292f6e7d4be2f2e3b2633f9885fdd868526932` |
| [`concepts/armv8.0-a.descriptor`](concepts/armv8.0-a.descriptor) | armv8.0-a, aarch64-baseline | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec21d5fa9f34fc96143ec7081fd5a0abce25cb2b9d7c80d1fac524ce68f25ead` |
| [`concepts/bitcoin-proof-of-work.descriptor`](concepts/bitcoin-proof-of-work.descriptor) | bitcoin-proof-of-work, sha256d-pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b6ef38d1bdbe19f5a8f945cb9bc61e89004dd660f8a7e25ad4049c264d3efa2b` |
| [`concepts/block-device.descriptor`](concepts/block-device.descriptor) | block-device, disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f6742a13024ee6165ac1f17343bdbdcb98742e47d02b0502bea7ed1cdbc3ae6e` |
| [`concepts/core.descriptor`](concepts/core.descriptor) | core, virtual cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06b166d083707d5e22e876e06752b397b961b57898d0172e8575bb8391a3ad02` |
| [`concepts/edwards25519-point-bytes.descriptor`](concepts/edwards25519-point-bytes.descriptor) | edwards25519-point-bytes, point as 32 bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:98f95ea52f6ff10bd7cddcc1b8a70a819bdfb9611218df56e92c7b783c41d286` |
| [`concepts/edwards25519.descriptor`](concepts/edwards25519.descriptor) | edwards25519, curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7bf52bc3b03fea3a9a217ed622fb1ec5f1e2916d6fb29254691e7256342fa360` |
| [`concepts/ergo-proof-of-work.descriptor`](concepts/ergo-proof-of-work.descriptor) | ergo-proof-of-work, autolykos2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:15a43249fb7544ff9e0e955420884c480c53041321c9d16ac31e2cd691f865e2` |
| [`concepts/field-25519.descriptor`](concepts/field-25519.descriptor) | field-25519, numbers modulo 2^255-19 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:91c063b55c18b9b1f118b84bf026ad45ee900d43a6424dea39be44b184c38536` |
| [`concepts/instance.descriptor`](concepts/instance.descriptor) | instance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b8d68c8c604b9088f5ef6f63834a394e77b224fce3608bc1cb7b610755e6116b` |
| [`concepts/ledger.descriptor`](concepts/ledger.descriptor) | ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b8809754f5d701c813a31714379dba04abad3a2756691ae8bd9f9d394909ab4c` |
| [`concepts/linux-kernel-image-arm64.descriptor`](concepts/linux-kernel-image-arm64.descriptor) | linux-kernel-image-arm64, image | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a8f1bbca033ef081681da4b3ef77709ae608782a2c097f05cab540e964b57666` |
| [`concepts/linux-kernel-image-x86-64.descriptor`](concepts/linux-kernel-image-x86-64.descriptor) | linux-kernel-image-x86-64, bzimage | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d25b073480c89932d8f4b713e69d85a8fecda389c6ff5151b264669fbb68c57` |
| [`concepts/linux-syscalls-aarch64.descriptor`](concepts/linux-syscalls-aarch64.descriptor) | linux-syscalls-aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f14fa75e7699b44254791ff00880080bbedb33ba3b5300e1330042816b1e084c` |
| [`concepts/linux-syscalls-x86-64.descriptor`](concepts/linux-syscalls-x86-64.descriptor) | linux-syscalls-x86-64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:be16a9910dede58199709720ad1a02b2a59ee6c48c3c4c85a5dae2c5573f497d` |
| [`concepts/movement.descriptor`](concepts/movement.descriptor) | movement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa34bbfa9a711256c881bed4c504a787a404c80aa4e3fc1f040b2fb4dd21e10d` |
| [`concepts/node.descriptor`](concepts/node.descriptor) | node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f6394135a34c19e4484ad604e680a23f2637c7e81d7c21e012edc3a1ba07f0c8` |
| [`concepts/number-in-bytes.descriptor`](concepts/number-in-bytes.descriptor) | number-in-bytes, little-endian, big-endian | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:37837bc9c71a4daa913d8a251f4ddc7945684a5624673fdd18398f3bc5bbd5eb` |
| [`concepts/pci-function-id.descriptor`](concepts/pci-function-id.descriptor) | pci-function-id, pci-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aeca7c5852af936e993320ab494bfdbbcb9bc6a41d6fdcdbfd1fb7b93272e286` |
| [`concepts/ram.descriptor`](concepts/ram.descriptor) | ram, memory | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1b29846e39374682b58f40a7b0bb88313ae6d521de935d2c6314b86731baee8f` |
| [`concepts/service.descriptor`](concepts/service.descriptor) | service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:da41fedf270028d947c47d2ff2aa610202dfc7d8336323bd062d34fbcf6d82ec` |
| [`concepts/sha-256.descriptor`](concepts/sha-256.descriptor) | sha-256, hash, digest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cbcb3987924bce09f013e22479c64322b2996a800585b3035be81342dbfac1ec` |
| [`concepts/sha-512.descriptor`](concepts/sha-512.descriptor) | sha-512, hash, digest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a782a2d2f8da7544b905da6a3ba224a25a11607b33c0562d2c3509b68942e03` |
| [`concepts/usb-device-id.descriptor`](concepts/usb-device-id.descriptor) | usb-device-id, usb-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:786646fd5d0693495bbf83adf96c68e3d2271f44aecd0ab3364709fc28928232` |
| [`concepts/utc.descriptor`](concepts/utc.descriptor) | utc, coordinated universal time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:67617ebd47533a2d402670a85fd79cfddfcf06e015bd8a2db22c3ddf2a5bcfbe` |
| [`concepts/utf-8.descriptor`](concepts/utf-8.descriptor) | utf-8 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a237ed3cad8f6aaad865eb2b35fdc4abb68d447ed428cd4a02a36ba308fb9c90` |
| [`concepts/virtual-machine.descriptor`](concepts/virtual-machine.descriptor) | virtual-machine, guest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dda773777fea161055619a1c5c5f5f8b7996cd6e78fe6511f47583f638ae3371` |
| [`concepts/x86-64-v1.descriptor`](concepts/x86-64-v1.descriptor) | x86-64-v1 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aa612d86d35099b19b2d6797699bceb710208a2eed276664e26c50023a1af702` |
| [`contracts/payment/bitcoin-p2wpkh.descriptor`](contracts/payment/bitcoin-p2wpkh.descriptor) | bitcoin-p2wpkh | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:41dd42d0ffb3d3ac4813ef6bac63481e79c67a5b79fe39d4ec0e9852490fe75a` |
| [`contracts/payment/ergo-p2pk.descriptor`](contracts/payment/ergo-p2pk.descriptor) | ergo-p2pk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6444c536d21f4092855620f7748388e6eadf1483b69df8ec3ad02ca563d17eee` |
| [`contracts/reputation/ergo-reputation-proof.descriptor`](contracts/reputation/ergo-reputation-proof.descriptor) | ergo-reputation-proof, reputation proof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c7ecd3d5824ab7c3c2ddeba8d30636e17304c9a4733515035cfb8059133fe4b5` |
| [`dependency_sources/service-file.descriptor`](dependency_sources/service-file.descriptor) | service-file, on_filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af548adf445c5150d213d099abd61791155a37345c5eb80ca910557e1fa2658c` |
| [`documents/arm-ddi0487a-k.descriptor`](documents/arm-ddi0487a-k.descriptor) | arm-ddi0487a-k | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d7284545bb9c597c6a880bb27ae098572b4c87f36398992874d8cf12b302db30` |
| [`documents/arm-den0022c.descriptor`](documents/arm-den0022c.descriptor) | arm-den0022c | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:810a349f26721ed7d2c46da1908c6aeb3d07ae7903b829c7232d59d495533fdd` |
| [`documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor`](documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor) | bitcoin-core-28.1-arith_uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa15b7d632e7239bb0197610245baeb2005144a7af389f08bb8ba602dc4f5d17` |
| [`documents/bitcoin-core-28.1-chain.cpp.descriptor`](documents/bitcoin-core-28.1-chain.cpp.descriptor) | bitcoin-core-28.1-chain.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b64a8e445e407d021520f0df9bbc6cb10fa798989ff81b05ac6b3e38b6bcf482` |
| [`documents/bitcoin-core-28.1-chainparams.cpp.descriptor`](documents/bitcoin-core-28.1-chainparams.cpp.descriptor) | bitcoin-core-28.1-chainparams.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e25182b3b1ed5fee2bc5372769d44f2a0c5c7dcde1d3fbc19c99e62062bdf76` |
| [`documents/bitcoin-core-28.1-consensus-params.h.descriptor`](documents/bitcoin-core-28.1-consensus-params.h.descriptor) | bitcoin-core-28.1-consensus-params.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed40909532ef6451e0a003f38d5123fd31a1e55a5c55933dad2ba2bcd3770189` |
| [`documents/bitcoin-core-28.1-hash.h.descriptor`](documents/bitcoin-core-28.1-hash.h.descriptor) | bitcoin-core-28.1-hash.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b7d01456517abf36911344064d4ade36e06e30ab0f1d31653f390dedf6261b1` |
| [`documents/bitcoin-core-28.1-policy-policy.h.descriptor`](documents/bitcoin-core-28.1-policy-policy.h.descriptor) | bitcoin-core-28.1-policy-policy.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0be8519bef620f2668eff9be7b291999996c79e6ac5cc1a2204eb975c83d247a` |
| [`documents/bitcoin-core-28.1-pow.cpp.descriptor`](documents/bitcoin-core-28.1-pow.cpp.descriptor) | bitcoin-core-28.1-pow.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e1be0083a8e645a3ee95584df0ce63562a0a383e16f4b627a24a9dd1a3164fca` |
| [`documents/bitcoin-core-28.1-primitives-block.cpp.descriptor`](documents/bitcoin-core-28.1-primitives-block.cpp.descriptor) | bitcoin-core-28.1-primitives-block.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e381dedc920521eb31ae0a1829e927a70c28f2b858b6ed3388175108e5540346` |
| [`documents/bitcoin-core-28.1-primitives-block.h.descriptor`](documents/bitcoin-core-28.1-primitives-block.h.descriptor) | bitcoin-core-28.1-primitives-block.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d84694b710854ab2a11e5745d5445c4bff1ad91f733140edf04a61ac95a7f6e5` |
| [`documents/bitcoin-core-28.1-primitives-transaction.h.descriptor`](documents/bitcoin-core-28.1-primitives-transaction.h.descriptor) | bitcoin-core-28.1-primitives-transaction.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e9cca498dacd1e86220ceae2d1a2ad0f9f91b31e9debca81bcea5934d9a566b` |
| [`documents/bitcoin-core-28.1-script-script.h.descriptor`](documents/bitcoin-core-28.1-script-script.h.descriptor) | bitcoin-core-28.1-script-script.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:88d532efcd69ffcf6cc537b98ebb4ac14fafd80335714251de3041593c43b5d4` |
| [`documents/bitcoin-core-28.1-signet.cpp.descriptor`](documents/bitcoin-core-28.1-signet.cpp.descriptor) | bitcoin-core-28.1-signet.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06fbb495d1f41c21e7fc776973a0bd09cac2e261be0053326c9745adff5d252e` |
| [`documents/bitcoin-core-28.1-uint256.cpp.descriptor`](documents/bitcoin-core-28.1-uint256.cpp.descriptor) | bitcoin-core-28.1-uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9af743a874f49dec9f4d5c8493ad16b7b316dcce5f317d5ac16a7086230feaaf` |
| [`documents/buffer-proto.descriptor`](documents/buffer-proto.descriptor) | buffer-proto | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:98f5d5f47254fed1d2e2341b5254b4bc73d7a8f8a387ed546566c23202ec5da6` |
| [`documents/busybox-1.37.0-linux-amd64.descriptor`](documents/busybox-1.37.0-linux-amd64.descriptor) | busybox-1.37.0-linux-amd64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5c5c21d8ae39b3fdaebd250b12fe60240db381d94721e108efd8e7039967438` |
| [`documents/busybox-1.37.0-linux-arm64.descriptor`](documents/busybox-1.37.0-linux-arm64.descriptor) | busybox-1.37.0-linux-arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:322e9b77b924299be63b175495f7372cdc61531de62d8cd4969067dc9cd89dbc` |
| [`documents/busybox-1.37.0-source.descriptor`](documents/busybox-1.37.0-source.descriptor) | busybox-1.37.0-source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02f905e0ef7398ecc786a74043d97ba83303fadb8f804eedeae727aec33e9fcf` |
| [`documents/bzip2-1.0.8-manual.descriptor`](documents/bzip2-1.0.8-manual.descriptor) | bzip2-1.0.8-manual | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e64c20e3cb66050811dfcc4ed96a2b14b41fcb3821a1ae70abe09578ae3f9bd3` |
| [`documents/celaut-proto-amount.descriptor`](documents/celaut-proto-amount.descriptor) | celaut-proto-amount, celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f5142de01a4ac56fd0301bece53bb2bce63d391dc76e6f9206395d4e5d9620a9` |
| [`documents/celaut-proto-architecture-resources.descriptor`](documents/celaut-proto-architecture-resources.descriptor) | celaut-proto-architecture-resources, celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:843edf67c2e5b7a795956ababc89e57d8109cb53cf97699cca521f9fdad2ba44` |
| [`documents/celaut-proto-balance-movement.descriptor`](documents/celaut-proto-balance-movement.descriptor) | celaut-proto-balance-movement, celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:00576ae72f327026ab2dcd1a4abbbbe7d0cf31ce59020c9ee225632ec8337c47` |
| [`documents/celaut-proto-balance-statement.descriptor`](documents/celaut-proto-balance-statement.descriptor) | celaut-proto-balance-statement, celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:baf58b3ab5e7a97b04d188a10cb299f4a001f4751048cf330792a110e7e83338` |
| [`documents/celaut-proto-bytes-key-value.descriptor`](documents/celaut-proto-bytes-key-value.descriptor) | celaut-proto-bytes-key-value, celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5200890f0a6919df6efa4e28f3e0e39e36c7bd184a9cfd1ecf2f047337c46691` |
| [`documents/celaut-proto-client.descriptor`](documents/celaut-proto-client.descriptor) | celaut-proto-client, celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f3faa033f7eeb340ea4a98c9d3a1ff97e8a7a8bd63e8c5065327dc78ed07303e` |
| [`documents/celaut-proto-contract-rate.descriptor`](documents/celaut-proto-contract-rate.descriptor) | celaut-proto-contract-rate, celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2551be4e447c88cffc328cb6f8fd241776e740bbfc5827e2f79ec90c974fd8a2` |
| [`documents/celaut-proto-contract.descriptor`](documents/celaut-proto-contract.descriptor) | celaut-proto-contract, celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0c9ccbd3f1d3b476ca4db2c4d10f7d8917e2b298728fb5b751f4e588954f82d0` |
| [`documents/celaut-proto-descriptor-key-value.descriptor`](documents/celaut-proto-descriptor-key-value.descriptor) | celaut-proto-descriptor-key-value, celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:34d01a711048fe6c53470ce83aa07c52b90b522d48b542bd4c2cde7e8b7ec18a` |
| [`documents/celaut-proto-descriptor.descriptor`](documents/celaut-proto-descriptor.descriptor) | celaut-proto-descriptor, celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:13a014cd8e66b6a6428d37b6339ab3478b710082cf547ec6d8674354443717a8` |
| [`documents/celaut-proto-device.descriptor`](documents/celaut-proto-device.descriptor) | celaut-proto-device, celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73e809a9a50e3e05cac28e195b8909a22848bec0e77c6ff3ff13382632597512` |
| [`documents/celaut-proto-estimated-cost.descriptor`](documents/celaut-proto-estimated-cost.descriptor) | celaut-proto-estimated-cost, celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c724de0d60f014eafd733b3937c7c9fbab132e9d7588c0c83793a2f63508a97d` |
| [`documents/celaut-proto-event-chain.descriptor`](documents/celaut-proto-event-chain.descriptor) | celaut-proto-event-chain, celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:26ded0fc1649199ab58b05608631a34b62330e76518e1ca100dd25911f525a16` |
| [`documents/celaut-proto-formal-part.descriptor`](documents/celaut-proto-formal-part.descriptor) | celaut-proto-formal-part, celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec5bf0337cd72df82384e843d6dc7b922c21e680a13afd4af8de26e64be7626d` |
| [`documents/celaut-proto-hash.descriptor`](documents/celaut-proto-hash.descriptor) | celaut-proto-hash, celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06756db60bd125d669402f2f650e5238475b1394383174923b2c6350a5c669af` |
| [`documents/celaut-proto-layer.descriptor`](documents/celaut-proto-layer.descriptor) | celaut-proto-layer, celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b4a3663fb1936b591f83334538607273cb5d77a3eca425a14cde764f5d710f72` |
| [`documents/celaut-proto-limit.descriptor`](documents/celaut-proto-limit.descriptor) | celaut-proto-limit, celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4aca4fa7d9fb7c28b6ad9bdaa337185c42682174a2cc2779c6b81d9870abf795` |
| [`documents/celaut-proto-peer.descriptor`](documents/celaut-proto-peer.descriptor) | celaut-proto-peer, celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8d12191f410b985b9f993693527d142e631e43575882df0c22bc23f8620d339a` |
| [`documents/celaut-proto-policy.descriptor`](documents/celaut-proto-policy.descriptor) | celaut-proto-policy, celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bd366faf17bb497d23ab54e669b2f3e460ba33cc688f40c907c5d8baea16b060` |
| [`documents/celaut-proto-quantity.descriptor`](documents/celaut-proto-quantity.descriptor) | celaut-proto-quantity, celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1934a4bd5ee6149730ac9af330906627932ac866782231500c384c234d61cc2d` |
| [`documents/celaut-proto-rate.descriptor`](documents/celaut-proto-rate.descriptor) | celaut-proto-rate, celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:abf9aa4bc25d577ed72dab1c31ec3133f6ebfaca38e1c547a548e46957fa253b` |
| [`documents/celaut-proto-reputation-opinion.descriptor`](documents/celaut-proto-reputation-opinion.descriptor) | celaut-proto-reputation-opinion, celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2db4a27dcb1927e8dbce70b1307ca56cc33e5cac3c042bfd15394dc78bb07214` |
| [`documents/celaut-proto-reputation-proof.descriptor`](documents/celaut-proto-reputation-proof.descriptor) | celaut-proto-reputation-proof, celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed881d608e981748210ead4829903e50900965378183b69e7bcbd91958eca3ff` |
| [`documents/celaut-proto-service-api-slot.descriptor`](documents/celaut-proto-service-api-slot.descriptor) | celaut-proto-service-api-slot, celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8b3a52aa645505aacba2b4132abdbb575f15fc501d3a15f67a4039f4720b4b92` |
| [`documents/celaut-proto-service-api.descriptor`](documents/celaut-proto-service-api.descriptor) | celaut-proto-service-api, celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2ed31328756d8704f2529b0862b7fb3237a9bd5d61b1b885662014efbdd8055e` |
| [`documents/celaut-proto-service-container-init.descriptor`](documents/celaut-proto-service-container-init.descriptor) | celaut-proto-service-container-init, celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:affdef63e71783e7f6b240f8b6ac53f92af0be4ca268c2cd30c8604573c6d808` |
| [`documents/celaut-proto-service-container-resources.descriptor`](documents/celaut-proto-service-container-resources.descriptor) | celaut-proto-service-container-resources, celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d88edb28068f5b80be05529d98f5f5811c54f8fa58a34848243215a2181db4a` |
| [`documents/celaut-proto-service-container.descriptor`](documents/celaut-proto-service-container.descriptor) | celaut-proto-service-container, celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3de04d32190c3bbe9a08a71ddfeb2db57e3753f2eed577b9b3d964505328dc6f` |
| [`documents/celaut-proto-service-network.descriptor`](documents/celaut-proto-service-network.descriptor) | celaut-proto-service-network, celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:508fe4bec292ffc8c7b8ca7d0834788a38e742b22130d7a7c1c3282b8c12eaf6` |
| [`documents/celaut-proto-service.descriptor`](documents/celaut-proto-service.descriptor) | celaut-proto-service, celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f090d9e048e4a8f87950b4b576fd2d28d0dc487e4f240f43e3caff7ac7131e16` |
| [`documents/celaut-proto-signed.descriptor`](documents/celaut-proto-signed.descriptor) | celaut-proto-signed, celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ffac5e956ca4c5e547a7d1ea4efcd6da654fb56a30b716de997dd9a2f0355b2c` |
| [`documents/celaut-proto-start-receipt.descriptor`](documents/celaut-proto-start-receipt.descriptor) | celaut-proto-start-receipt, celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba36ce389122c37ee6f6900ac374505b5c65032e1ff1024ab41330e6faa7fe44` |
| [`documents/celaut-proto-tunnel-checkpoint.descriptor`](documents/celaut-proto-tunnel-checkpoint.descriptor) | celaut-proto-tunnel-checkpoint, celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02e4160cf16f954d02a864c3bf1ed5bb0e5bc32644b54077b636e75125b600b0` |
| [`documents/celaut-proto-uri.descriptor`](documents/celaut-proto-uri.descriptor) | celaut-proto-uri, celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0d229dbd598cca24f92e1dd7eee3164955078f636901d11da0fec5584c9ea97a` |
| [`documents/chat-proto-chat-chat-entry.descriptor`](documents/chat-proto-chat-chat-entry.descriptor) | chat-proto-chat-chat-entry, celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f602b3a037cac3330834d868aa1e1198d38d08dd15cd3b2aa85c77ca4170d40` |
| [`documents/commonmark-0.31.2.descriptor`](documents/commonmark-0.31.2.descriptor) | commonmark-0.31.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:24c84c6be3159ec881d9ee0ff6f0df22423dc40ebff5b7b8e6a1ee00e8de18d1` |
| [`documents/devicetree-specification-v0.4.descriptor`](documents/devicetree-specification-v0.4.descriptor) | devicetree-specification-v0.4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aa35529525658b42d19ea1e68db4d9e24d0bb6c619b3e53b72a4e3314a8a074d` |
| [`documents/dt-schema-v2026.09-chosen.descriptor`](documents/dt-schema-v2026.09-chosen.descriptor) | dt-schema-v2026.09-chosen | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f2c65e2b7abed4f02e2d270c75978637bf14ee19b57ac3c5328103e43625d224` |
| [`documents/dt-schema-v2026.09-types.descriptor`](documents/dt-schema-v2026.09-types.descriptor) | dt-schema-v2026.09-types | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6f520f7e4a486964d391e84370c27ee12ec2f6ed8f7f73e2ff29767a1211f171` |
| [`documents/ergo-6.0.8-application-conf.descriptor`](documents/ergo-6.0.8-application-conf.descriptor) | ergo-6.0.8-application-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:643c5b08de04f748bf4b5bf49f211b7141c8f6912d6b77d8e03a4e7bf26512e8` |
| [`documents/ergo-6.0.8-autolykos-pow-scheme.descriptor`](documents/ergo-6.0.8-autolykos-pow-scheme.descriptor) | ergo-6.0.8-autolykos-pow-scheme | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:115ed93983d73cb4ffc91629abdd4d9dfa43eb67c5466652a717b534f574b5d6` |
| [`documents/ergo-6.0.8-autolykos-solution.descriptor`](documents/ergo-6.0.8-autolykos-solution.descriptor) | ergo-6.0.8-autolykos-solution | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6180be8376783e9a462bf22b31fda4d0256012035fa0670f95f3d4484d462480` |
| [`documents/ergo-6.0.8-constants.descriptor`](documents/ergo-6.0.8-constants.descriptor) | ergo-6.0.8-constants | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:530a5e8913496fd6ffbe371879c93da72e917ba46090c35d6b7de6dc3027bf30` |
| [`documents/ergo-6.0.8-difficulty-adjustment.descriptor`](documents/ergo-6.0.8-difficulty-adjustment.descriptor) | ergo-6.0.8-difficulty-adjustment | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96b0c5044e01a49950cece7fc6959aad3114c7fb9c440573a1bb5a69d5a921fc` |
| [`documents/ergo-6.0.8-difficulty-serializer.descriptor`](documents/ergo-6.0.8-difficulty-serializer.descriptor) | ergo-6.0.8-difficulty-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c62b4743e49a57d58632a131e5d08306eab9fb96497f98e45695fb22933377d2` |
| [`documents/ergo-6.0.8-header-serializer.descriptor`](documents/ergo-6.0.8-header-serializer.descriptor) | ergo-6.0.8-header-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:76b4df26546c9fe7a6517344d6bdf3f12241a57c8a343e02e7699115451e082b` |
| [`documents/ergo-6.0.8-header.descriptor`](documents/ergo-6.0.8-header.descriptor) | ergo-6.0.8-header | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7cd236df0b3e037ef73f44dc8892f722f14cdabd14b5389c038fe420afcd0667` |
| [`documents/ergo-6.0.8-headers-processor.descriptor`](documents/ergo-6.0.8-headers-processor.descriptor) | ergo-6.0.8-headers-processor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:107120ea8397934ed4da6502d454098983c668b3416ef11173f34176a3c4fd5d` |
| [`documents/ergo-6.0.8-mainnet-conf.descriptor`](documents/ergo-6.0.8-mainnet-conf.descriptor) | ergo-6.0.8-mainnet-conf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fe118240c77fc31b6c46c5dfab640d32bf4ca096fe22268ba2fb45e30de2ac85` |
| [`documents/ergo-6.0.8-openapi.descriptor`](documents/ergo-6.0.8-openapi.descriptor) | ergo-6.0.8-openapi | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:567ee8fd554410491ef01a9a865248db9392cf11df55c7416d7f1865a0aba3ff` |
| [`documents/ergo-eip-37.descriptor`](documents/ergo-eip-37.descriptor) | ergo-eip-37 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:35995965f5965698587f65519533fd25b3c93f4a9de25e7ba1784ae53dce3c70` |
| [`documents/ergo-eip-4.descriptor`](documents/ergo-eip-4.descriptor) | ergo-eip-4 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45ff37f27615c2dec84d0abb65451c037dae8fe7365faf3eee5023feb058a452` |
| [`documents/grpc-protocol-http2.descriptor`](documents/grpc-protocol-http2.descriptor) | grpc-protocol-http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f0ec6b67d872ce5f1b3f7b7d7b43ea320c46e4d40d43a5299106858d3926dfbd` |
| [`documents/grpc-status-codes.descriptor`](documents/grpc-status-codes.descriptor) | grpc-status-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b17c95f8f4e6b23aa070eecc4519f9410877bdd96b9169edbb007d80404a8230` |
| [`documents/html-4.01.descriptor`](documents/html-4.01.descriptor) | html-4.01 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d162eb129bce231795322a5acc52e01edd84545ca1a480b9d2a39fd55bfce3bb` |
| [`documents/html-5.2.descriptor`](documents/html-5.2.descriptor) | html-5.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2b063f7c1c023a66633f95b24e14170543b4ac6ecaaf7d9efe940a9e012096b4` |
| [`documents/intel-sdm-325462-093.descriptor`](documents/intel-sdm-325462-093.descriptor) | intel-sdm-325462-093 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:68d06f57426e4b094e5e9e396336535cb8176e3027f3795e4f6b3e84963f015c` |
| [`documents/iso-c99-n1256.descriptor`](documents/iso-c99-n1256.descriptor) | iso-c99-n1256 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:015f5c91e30adec034d27776c94b7941bef3e48a13b7608fcbb87910d08a935f` |
| [`documents/itu-r-tf-460-6.descriptor`](documents/itu-r-tf-460-6.descriptor) | itu-r-tf-460-6 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d0bd7c2ec5707261729c107f3261edcafdce56049c576b4d7f5770619d2ee7a` |
| [`documents/linux-6.12-arm64-booting.descriptor`](documents/linux-6.12-arm64-booting.descriptor) | linux-6.12-arm64-booting | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c3e9cb27c7a2f96dd4f2122e297b3f5f3d6a647eb8ff5a93571cfa9b0abca7fb` |
| [`documents/linux-6.12-arm64-elf-hwcaps.descriptor`](documents/linux-6.12-arm64-elf-hwcaps.descriptor) | linux-6.12-arm64-elf-hwcaps | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e9d715ca03b1fd5a2273afe66edd2d5e0014c1e3646243ee329fcb6b8ce22d8` |
| [`documents/linux-6.12-arm64-syscall-abis.descriptor`](documents/linux-6.12-arm64-syscall-abis.descriptor) | linux-6.12-arm64-syscall-abis | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e024823d3d94d89e9aba6f569b35e8b5ce26c14ac790002b0071a74a8d8c9a18` |
| [`documents/linux-6.12-devices.descriptor`](documents/linux-6.12-devices.descriptor) | linux-6.12-devices | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e3727d56eafeff53636fa37d9e04a1988e47bd31b75753d657b08386375dfb31` |
| [`documents/linux-6.12-initramfs-buffer-format.descriptor`](documents/linux-6.12-initramfs-buffer-format.descriptor) | linux-6.12-initramfs-buffer-format | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c54f475a16f8f3d07377ef2f8722c19c56f0b2cbc4f02f94fd18dbe4eaf3d940` |
| [`documents/linux-6.12-pci-ecam.descriptor`](documents/linux-6.12-pci-ecam.descriptor) | linux-6.12-pci-ecam | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c4ab5d9fc33b40e1d7cfb3522fbe4e8b0eeedb13dd1409ccd4b54be327b21e6a` |
| [`documents/linux-6.12-pci-regs.descriptor`](documents/linux-6.12-pci-regs.descriptor) | linux-6.12-pci-regs | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b57151313eb3ec18836b20c526ee753616a9546412dbaa4a494bfd04fe75e4fa` |
| [`documents/linux-6.12-psci-binding.descriptor`](documents/linux-6.12-psci-binding.descriptor) | linux-6.12-psci-binding | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e8a09e823c92a22ac4e96038b007a6bca411f5249d4058d03539f06d502db31a` |
| [`documents/linux-6.12-syscall-64-table.descriptor`](documents/linux-6.12-syscall-64-table.descriptor) | linux-6.12-syscall-64-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:54eb16ccfd39af17c03e9a165aa1f47a63ec368a0168faf83b4880e91aa33ab3` |
| [`documents/linux-6.12-syscall-table.descriptor`](documents/linux-6.12-syscall-table.descriptor) | linux-6.12-syscall-table | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:18c174d0ab36a800ff6e8dd6c93420f8d38a7bbccac840c96f98f412b3f53c2b` |
| [`documents/linux-6.12-x86-boot-protocol.descriptor`](documents/linux-6.12-x86-boot-protocol.descriptor) | linux-6.12-x86-boot-protocol | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2476cd968bae1308180f27174e90ac8a9f67e4ed3d61e6a2b94f9f780f277f32` |
| [`documents/linux-6.12-x86-zero-page.descriptor`](documents/linux-6.12-x86-zero-page.descriptor) | linux-6.12-x86-zero-page | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2e0488b482cf9e1328c1330a990fb953e01669a3ffed3cc3e58b445b33a64376` |
| [`documents/man-pages-6.10.descriptor`](documents/man-pages-6.10.descriptor) | man-pages-6.10 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e84e6e92ef4a2467f2ce5f29764a68a2eac8d95293cb646496ec7b72fbcd7f5` |
| [`documents/nist-fips-202.descriptor`](documents/nist-fips-202.descriptor) | nist-fips-202 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f9b872985b6d311f47add3f94b41caf9e5034ba1723b69244ab456d904b4b397` |
| [`documents/nist-fips-204.descriptor`](documents/nist-fips-204.descriptor) | nist-fips-204 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b60dc7c97bca7c48e4e9992436223f27b07c96bc77f4f0b67634b253c4c4dbbe` |
| [`documents/observe-proto-observe-observe-checkpoint.descriptor`](documents/observe-proto-observe-observe-checkpoint.descriptor) | observe-proto-observe-observe-checkpoint, celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48e2165b2f28e14d9d8827c80f12c1a79d4f7cb3a9a877910cc5370099accf3e` |
| [`documents/openapi-3.0.2.descriptor`](documents/openapi-3.0.2.descriptor) | openapi-3.0.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:763456c2b5fb6a9d1e7f86f03f94e7d2d8e1939ddb48e992923c9f648a9bd5ec` |
| [`documents/pdf-32000-1-2008.descriptor`](documents/pdf-32000-1-2008.descriptor) | pdf-32000-1-2008 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:17ed0cd11710478836ba97de87dc2e5a2a37e40c5e1bab734254483ade43ea35` |
| [`documents/posix-2024-base-definitions-chapter-3.descriptor`](documents/posix-2024-base-definitions-chapter-3.descriptor) | posix-2024-base-definitions-chapter-3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:406361dd5c88e7a71d86ffdb95219defd3cea8323dca0893d303129296669401` |
| [`documents/posix-2024-pax.descriptor`](documents/posix-2024-pax.descriptor) | posix-2024-pax | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a5f7ec19d1b00a90ef42a5d45da7ba9554cf4cb2afb67609b570af69db4ae721` |
| [`documents/protobuf-dev-encoding-7712b0c3.descriptor`](documents/protobuf-dev-encoding-7712b0c3.descriptor) | protobuf-dev-encoding-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bcf49ee8f2b2ef864f737a992b1c6095f60714c8bbce381bcee75bbe423fc137` |
| [`documents/protobuf-dev-proto3-spec-7712b0c3.descriptor`](documents/protobuf-dev-proto3-spec-7712b0c3.descriptor) | protobuf-dev-proto3-spec-7712b0c3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f7e6c2b8d7789cc7620a6036cab3c47d8a50ac799807152556a3d7fed909d4f0` |
| [`documents/restructuredtext-0.21.2.descriptor`](documents/restructuredtext-0.21.2.descriptor) | restructuredtext-0.21.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fcd9e9917fb4b0a0f88deffeb7eefbf825068d5d5457cae4bbf3df8fea7ccdbd` |
| [`documents/rfc-1034.descriptor`](documents/rfc-1034.descriptor) | rfc-1034 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5c32e251af7df512c0fc4e0162db5ae104be91b1463dd3669c876c3c0e34bbb2` |
| [`documents/rfc-1035.descriptor`](documents/rfc-1035.descriptor) | rfc-1035 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:91c95e33dbcda38993c553f125465b5fa4050229bc1a07aae87abf0aa6625255` |
| [`documents/rfc-20.descriptor`](documents/rfc-20.descriptor) | rfc-20 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b96c9ff55691b1300e9342844a49e4e4999a070b87eca5a6e748d3f40a1eb1e6` |
| [`documents/rfc-2045.descriptor`](documents/rfc-2045.descriptor) | rfc-2045 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:69d54574ccf9d3fb517acbbfcd4adb1a84f352d5b81d03efa3776e735c70fc82` |
| [`documents/rfc-3629.descriptor`](documents/rfc-3629.descriptor) | rfc-3629 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d64aba479d722fcfc33c3fafd0b02988e901ddbfbcc567b793a83e7fd7a1e5d8` |
| [`documents/rfc-3986.descriptor`](documents/rfc-3986.descriptor) | rfc-3986 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:11104531206fdf792f572cd86137da91e20fe9b89a8b1e9f8bef44804d78814d` |
| [`documents/rfc-4648.descriptor`](documents/rfc-4648.descriptor) | rfc-4648 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:10bb2768066e8c92ad6107a4ca632df0ed06cceeff06de62e4b93854a5d273b2` |
| [`documents/rfc-5234.descriptor`](documents/rfc-5234.descriptor) | rfc-5234 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa6a37c6cfb7d5f04c244485d92529eb34e0013b00a6fe74db9510a5e93c39d9` |
| [`documents/rfc-5280.descriptor`](documents/rfc-5280.descriptor) | rfc-5280 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4b0e9c5468d6f83d6a23c2985fd945a7682c42225dfc8943236ad49dec8b1b8e` |
| [`documents/rfc-5322.descriptor`](documents/rfc-5322.descriptor) | rfc-5322 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba6b3299142c501cac6041f47fb14b52f98bef00f39aa322951a9fc5965f9b84` |
| [`documents/rfc-5480.descriptor`](documents/rfc-5480.descriptor) | rfc-5480 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b0a8038ca3474dc158ef3a2ee89fee974288d784bf0ae1c27efd3268ad2ddfcf` |
| [`documents/rfc-7301.descriptor`](documents/rfc-7301.descriptor) | rfc-7301 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f22d40f110a00329f71b1a9f56d271b25fba46d602a9135ec5dc0a714261246a` |
| [`documents/rfc-7405.descriptor`](documents/rfc-7405.descriptor) | rfc-7405 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:56aff31c14d342d24a921494d30fa684966a7fd70dedadea2ff23e537cfcfc40` |
| [`documents/rfc-7541.descriptor`](documents/rfc-7541.descriptor) | rfc-7541 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4db2c037e0ea1aadb8f8cdbb7939e17e4ed7c965a3dbe6f067ec08cafa79cf91` |
| [`documents/rfc-768.descriptor`](documents/rfc-768.descriptor) | rfc-768 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c3dac3053f37294c9101baca87365c4bf3c8a6283876c3879e6c30b63c605bf` |
| [`documents/rfc-7693.descriptor`](documents/rfc-7693.descriptor) | rfc-7693 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:acfe167e7c9db8ffb7adee869ac8e0fde9e4e51d68c7451c81115bf330b696e6` |
| [`documents/rfc-791.descriptor`](documents/rfc-791.descriptor) | rfc-791 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d535d150c3b24a5146d2021c7c2c82fa6fd88379ff638f2cd24d6a67d87c1d9` |
| [`documents/rfc-8259.descriptor`](documents/rfc-8259.descriptor) | rfc-8259 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f71a67fd572932a0f52318806c0c457b25a467764047f5477b2b8df64be7dea` |
| [`documents/rfc-8446.descriptor`](documents/rfc-8446.descriptor) | rfc-8446 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2ff235f6687aa77d7fda7b468fa40a202bc73641bee5b98d40f6db370f7fd4be` |
| [`documents/rfc-8785.descriptor`](documents/rfc-8785.descriptor) | rfc-8785 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:53a4aea1cb1746725d843b45eaa5edb042a936555ed1cd5a5e54c9794fcb67f8` |
| [`documents/rfc-9110.descriptor`](documents/rfc-9110.descriptor) | rfc-9110 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:63ceafe600c05befed88e7f9d7e8a945c4eb765375a3477b78b96d5f512096ab` |
| [`documents/rfc-9112.descriptor`](documents/rfc-9112.descriptor) | rfc-9112 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9225829df2e5ff1ce7b4b64317d24a986361613d278fecc802e1e34077caca62` |
| [`documents/rfc-9113.descriptor`](documents/rfc-9113.descriptor) | rfc-9113 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b78686337b3dae51aa878931f295d60c03bbbc4466d8cbdce0cdf56cdb73ded` |
| [`documents/rfc-9293.descriptor`](documents/rfc-9293.descriptor) | rfc-9293 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e7394ed1fc2a40524b76118935c0cd14d5e48c90ae7a6dde0e2ef5fd1332927b` |
| [`documents/sec1-v2.descriptor`](documents/sec1-v2.descriptor) | sec1-v2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:68d300e7c580572328448d1640dd07cc22b500da9a6ad1d3abea1174598b6c96` |
| [`documents/sec2-v2.descriptor`](documents/sec2-v2.descriptor) | sec2-v2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c4f18202d7d21134d1da7d311ad36200cb23a00bd3b57abd315c34b6c30a8eed` |
| [`documents/sigma-6.0.7-colls.descriptor`](documents/sigma-6.0.7-colls.descriptor) | sigma-6.0.7-colls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:58cc44a1cf4646e1eaf9d6673b35d4fcb16b84f48ef59d044cd30daad11f36b7` |
| [`documents/sigma-6.0.7-constant-serializer.descriptor`](documents/sigma-6.0.7-constant-serializer.descriptor) | sigma-6.0.7-constant-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fd90b971d466f15782877c2a2a9a68f1bf0ac11fabda6838071688b44ad2126f` |
| [`documents/sigma-6.0.7-core-data-serializer.descriptor`](documents/sigma-6.0.7-core-data-serializer.descriptor) | sigma-6.0.7-core-data-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a096149ed14d89f9006757b9bcbaa4ecf77d1607e41fddfc645189dc3454099b` |
| [`documents/sigma-6.0.7-ergobox.descriptor`](documents/sigma-6.0.7-ergobox.descriptor) | sigma-6.0.7-ergobox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f564ee84d8ce681f4cb1fd3472f2334f5178c29ed5e68fcb610e7f9a07b9594a` |
| [`documents/sigma-6.0.7-ergotree.descriptor`](documents/sigma-6.0.7-ergotree.descriptor) | sigma-6.0.7-ergotree | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cdba1393ba02c92f1ef0bd5858e6f7b6a02b32bfbf6291f8cfd01f6aa9c55b6d` |
| [`documents/sigma-6.0.7-group-element-serializer.descriptor`](documents/sigma-6.0.7-group-element-serializer.descriptor) | sigma-6.0.7-group-element-serializer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ca58761d10e97f3f90f52e13d2a3e18f0e7dec54cd2506c79be5d6c933bb4996` |
| [`documents/sigma-6.0.7-sigma-boolean.descriptor`](documents/sigma-6.0.7-sigma-boolean.descriptor) | sigma-6.0.7-sigma-boolean | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a7cc42fe1be08d7815805104b14928ab573ec75f5f3d4ba567901f0975e4b4e1` |
| [`documents/sigma-6.0.7-sigma-prop-codes.descriptor`](documents/sigma-6.0.7-sigma-prop-codes.descriptor) | sigma-6.0.7-sigma-prop-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cfacd71cd466dd6446bc9f1cf8292aa1a9887f07883257cc8cc50973d37e4ce5` |
| [`documents/sigma-6.0.7-stype.descriptor`](documents/sigma-6.0.7-stype.descriptor) | sigma-6.0.7-stype | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:841c358b8acbab120f744055a7683bde58574d3251b059fbb409ca3f2641cc54` |
| [`documents/sigma-6.0.7-type-codes.descriptor`](documents/sigma-6.0.7-type-codes.descriptor) | sigma-6.0.7-type-codes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7a0a704481bab5edab7602e1efb0c774bf803bbc22bd5cf975a5b145e537f1fb` |
| [`documents/stone.descriptor`](documents/stone.descriptor) | stone | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48d32b7890f788cf6043451c2bdc3d03a323e1ebc3174d7263ad30fbdc82dfcf` |
| [`documents/tis-elf-1.2.descriptor`](documents/tis-elf-1.2.descriptor) | tis-elf-1.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9d7392ad82371d4ad3a243d5b1b0649081677f2c21af0bc6f8537e12373c55e4` |
| [`documents/tor-rend-spec-v3-onion-addresses.descriptor`](documents/tor-rend-spec-v3-onion-addresses.descriptor) | tor-rend-spec-v3-onion-addresses | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4c0fc09610e2018c8eef99f6599704a82ecc30431e86ddf559f8bc5b64d69a20` |
| [`documents/unicode-18.0.0-unicodedata.descriptor`](documents/unicode-18.0.0-unicodedata.descriptor) | unicode-18.0.0-unicodedata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:888420a8c91946c0a81f0fabc2071617a15b1d3d5317c96849c68a6d94d1fda2` |
| [`documents/usb-2.0-specification.descriptor`](documents/usb-2.0-specification.descriptor) | usb-2.0-specification | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b20fc088ebc9c82c127bcf76fd51b922b89ec022a05add87f67be09b2a096679` |
| [`documents/virtio-1.3.descriptor`](documents/virtio-1.3.descriptor) | virtio-1.3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f7141ab44f00c9e3efc2a920e565ed589b0a7015b6aad5a5c446345696ed808` |
| [`documents/wg21-n4861.descriptor`](documents/wg21-n4861.descriptor) | wg21-n4861 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:545bbb3d89f68a77eed1aca2e71330a990a22418c8569ad3f00c02eaeddb1825` |
| [`documents/yaml-1.2.2-spec-md.descriptor`](documents/yaml-1.2.2-spec-md.descriptor) | yaml-1.2.2-spec-md | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a70f39fa2b60dd8d6dab2446e6daae4effecf672215c18f263a7901ba712903c` |
| [`documents/yaml-1.2.2.descriptor`](documents/yaml-1.2.2.descriptor) | yaml-1.2.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19dcfae80992d7de03b3c1efa8180aa127d1f012ef5f6311ec5005045d53622f` |
| [`environment_formats/any.descriptor`](environment_formats/any.descriptor) | any, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dc25c84f61dfb990f982c1e5c64f61c208f8c4aa87dd4c7fb43e1f58b819a446` |
| [`facts/architecture_resources/device-id.descriptor`](facts/architecture_resources/device-id.descriptor) | device-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:183323c4dfad50945e8df5f840d8bf0ad1502c855b70310fbe790c7fdb11244e` |
| [`facts/architecture_resources/device-links.descriptor`](facts/architecture_resources/device-links.descriptor) | device-links, nvlink | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:382180bffe3c113a53fd44757dba29365ca75204ac555c12499404bf7a2cb93d` |
| [`facts/architecture_resources/device-place.descriptor`](facts/architecture_resources/device-place.descriptor) | device-place, location | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0585edec10e398f12cc762f7f4883c9b7c2a89b55692cbeb5de34cf836f33e79` |
| [`facts/architecture_resources/pci-model.descriptor`](facts/architecture_resources/pci-model.descriptor) | pci-model, pci | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eae3e18a3bcc92b6626e5935b1f2d83db1897876049a16353f79ddb6f04f9105` |
| [`facts/architecture_resources/usb-model.descriptor`](facts/architecture_resources/usb-model.descriptor) | usb-model, usb | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d72a48bbfc8ba07d1684f2d40d3884101c784bfd2d285be0547fbcbdd383d395` |
| [`facts/start_receipt/device-models.descriptor`](facts/start_receipt/device-models.descriptor) | device-models | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:762f835d3f66c6f59537b43483f3a90112b08485c935729a33c70a5647f3d6b0` |
| [`facts/start_receipt/guest-kernel.descriptor`](facts/start_receipt/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c9cc375b3dbb2fc191ca089fcd9c4b048d225d4c721287e5afbda43f3de18ea4` |
| [`facts/uri/address-expiry.descriptor`](facts/uri/address-expiry.descriptor) | address-expiry, expiry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ddcb7006aeafde27196f2b41bc7ec8e5dde8a39d9eda0fc9d4a5c39f325c25ce` |
| [`fault_reasons/instance-hibernated-unannounced.descriptor`](fault_reasons/instance-hibernated-unannounced.descriptor) | instance-hibernated-unannounced, instance_hibernated_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:36038e81f5030ba4b8657c0129609b71888df666a3a180e10680045c610b0343` |
| [`fault_reasons/instance-stopped-unannounced.descriptor`](fault_reasons/instance-stopped-unannounced.descriptor) | instance-stopped-unannounced, instance_stopped_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:957648602cd7a6c077e053257fc5a113d44e250044d85765f52da85b038008c0` |
| [`fault_reasons/killed-with-mu.descriptor`](fault_reasons/killed-with-mu.descriptor) | killed-with-mu, killed_with_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:98d249575d119fc9f2de0896fcd5a9581be12c93aef380e5001e02042f531b19` |
| [`fault_reasons/maintenance-overcharged.descriptor`](fault_reasons/maintenance-overcharged.descriptor) | maintenance-overcharged, maintenance_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:448d2d4a2801a2530e097a1bfd91b4e4c311b102b8db769a195a7d401a8c519a` |
| [`fault_reasons/maintenance-while-unreachable.descriptor`](fault_reasons/maintenance-while-unreachable.descriptor) | maintenance-while-unreachable, maintenance_while_unreachable | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:629631d54f3c27df8321a96809590ab20948759ffa9c590166b48a51f5f302a5` |
| [`fault_reasons/statement-contradicts-receipt.descriptor`](fault_reasons/statement-contradicts-receipt.descriptor) | statement-contradicts-receipt, statement_contradicts_receipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:72f955363ae3cd2d282f26cd020e3de09f260c5e2d314ea0ce38454a418aa3b7` |
| [`fault_reasons/statement-inconsistent.descriptor`](fault_reasons/statement-inconsistent.descriptor) | statement-inconsistent, statement_inconsistent | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:21d2be398b28796d74b759bbdac0c610a710af7bb16a98079c05172825361e5e` |
| [`fault_reasons/statement-overcharged.descriptor`](fault_reasons/statement-overcharged.descriptor) | statement-overcharged, statement_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:872d63eb5850dc058830903bb74b0f7994769ce86cd5360d62c5316816cd2f51` |
| [`ledgers/bitcoin-mainnet.descriptor`](ledgers/bitcoin-mainnet.descriptor) | bitcoin-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c685eb722b3b41cc15ea7610a7d34c2f7f8d01a97e5933cfa094c25849ad1c21` |
| [`ledgers/bitcoin-regtest.descriptor`](ledgers/bitcoin-regtest.descriptor) | bitcoin-regtest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5dcd1d73de787b5e7d3eda06be60ae841ee4d36af2786b630a26d755f9dbc284` |
| [`ledgers/bitcoin-signet.descriptor`](ledgers/bitcoin-signet.descriptor) | bitcoin-signet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eda1c0b3e9d88148dbea35a083b11719266f902140435b2883b3b73f7c8b6d32` |
| [`ledgers/bitcoin-testnet.descriptor`](ledgers/bitcoin-testnet.descriptor) | bitcoin-testnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b74193622c0a734d226419981e7c38576da4da2a322ab7d6efa8f6747fe4df8c` |
| [`ledgers/ergo-mainnet.descriptor`](ledgers/ergo-mainnet.descriptor) | ergo-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:57370bd8e7e901f9f29214e281d37d2c893b94413b934b7e22839b25d4ff7c5b` |
| [`lexicons/arithmetic.descriptor`](lexicons/arithmetic.descriptor) | lexicon, arithmetic | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1a5435032d13ccd1b144c08e49ab7c10b9595ee2116a0c74a79c493fb4aa5d50` |
| [`lexicons/bitcoin-core.descriptor`](lexicons/bitcoin-core.descriptor) | lexicon, bitcoin | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:254f82c5e210e3a195f3d64cf06fdfcc07ca75d0c79a55acd793bec681685392` |
| [`lexicons/celaut-core.descriptor`](lexicons/celaut-core.descriptor) | lexicon, celaut | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8ea68957050bd0e0ab019ac83c5f9ffffde64911bf15c40c9c760fadf4ad07d2` |
| [`lexicons/cpu-architecture.descriptor`](lexicons/cpu-architecture.descriptor) | lexicon, cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e033dc908d7d5f4fd265d647ec8b297c825d26338826b3ff33185cf3a6064675` |
| [`lexicons/cryptography.descriptor`](lexicons/cryptography.descriptor) | lexicon, cryptography | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f15bae0d63bbabaf48910077636c046e07af467b892e68701fcab888d9ab7b63` |
| [`lexicons/ergo-sigma.descriptor`](lexicons/ergo-sigma.descriptor) | lexicon, ergo, sigma | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:72cb1f7f3c08c1af9e167eea3514c63703b84593722cef1960181ada1c5f6370` |
| [`lexicons/ledger-terms.descriptor`](lexicons/ledger-terms.descriptor) | lexicon, ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2c4a4a893e11ed8ec416094047a147c226d505ae396687db057ddecbd3aaee27` |
| [`lexicons/linux-abi.descriptor`](lexicons/linux-abi.descriptor) | lexicon, linux, busybox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8af75486815713debd7bf9926e1efd30afda2c1a3a054ecf7bd7ea5709e0a902` |
| [`lexicons/protobuf-encoding.descriptor`](lexicons/protobuf-encoding.descriptor) | lexicon, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9aa873602416b317105210cb3a63a85ca05d9f9f440d07b48a3d1b33613840f7` |
| [`lexicons/rpc-serialization.descriptor`](lexicons/rpc-serialization.descriptor) | lexicon, rpc, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96a45ed5e6c006c1d60684f7200a25d722f6ca0a7040a98bc2a974dc1fb8fe75` |
| [`lexicons/technical-english-core.descriptor`](lexicons/technical-english-core.descriptor) | lexicon | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9552e90bfbb171059c063549b0e6f41ba0af009869861d0666619decf78e8067` |
| [`lexicons/text-notation.descriptor`](lexicons/text-notation.descriptor) | lexicon, notation | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:637611226d475e961ff41595ead82e211d96cd685fa7d3ff6684340e10a7c3ff` |
| [`lexicons/web-formats.descriptor`](lexicons/web-formats.descriptor) | lexicon, web | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:da078429b6ff945300faf36be56deb155e9958963a5d628311bb3c637908eecd` |
| [`limits/calls.descriptor`](limits/calls.descriptor) | calls, rate limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6ca73352a6226ec646018fc051296b0b0d4c2b92f0c11a89877698f20653cc90` |
| [`limits/chat-message-bytes.descriptor`](limits/chat-message-bytes.descriptor) | chat-message-bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c80b7abf6c7b3e74969ba4672b9ff772c88a6b75c1598ab4fe685562ef2b8096` |
| [`limits/chat-stored.descriptor`](limits/chat-stored.descriptor) | chat-stored | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4f6eb53ca62d7fbfffd7fd4897591fb3398207edc56e3f9c93362e013c2aa973` |
| [`limits/descendant-accounts.descriptor`](limits/descendant-accounts.descriptor) | descendant-accounts | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5149eeb48b69355c770e2305c3410194f991aabb2a2d5a9fbb0d3e41950a96ab` |
| [`limits/descendant-depth.descriptor`](limits/descendant-depth.descriptor) | descendant-depth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e42f7f6a593933123392da2841a484b59f5b69587a6fc9890c803dd3629e5463` |
| [`limits/hibernated-disk.descriptor`](limits/hibernated-disk.descriptor) | hibernated-disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b79a954f1a3946a7239990eeb1f57083459495db0f4cbf8b59e53edfc1a3bb8e` |
| [`limits/hibernated-instances.descriptor`](limits/hibernated-instances.descriptor) | hibernated-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3ddbc2fdd7acc3b0a07b83905342b76e065bde97f3a53f3d077b13e45703f626` |
| [`limits/network-bytes-per-day.descriptor`](limits/network-bytes-per-day.descriptor) | network-bytes-per-day | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b9d161e73bc7cee5a658cc76b3b0d09561ab6874281de6bc4e91648834d29ca3` |
| [`limits/network-rate.descriptor`](limits/network-rate.descriptor) | network-rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b1113c7ac4053ce0fe4e1f651ce4a32939066b4d8900222155dc7717e78f1ca3` |
| [`limits/recursion-hops.descriptor`](limits/recursion-hops.descriptor) | recursion-hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:359ab97b60d1744bf2a85db0270ab9c55aadcc572568c890f86c638086e88b5d` |
| [`networks/all-addresses.descriptor`](networks/all-addresses.descriptor) | all-addresses, *, internet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8206b3bea1adf9f65937f76e4f9ffc1c7c754a106722d26920c44d14b8c6f84e` |
| [`networks/celaut-instances.descriptor`](networks/celaut-instances.descriptor) | celaut-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ad20e0ce0cdf6a3a2c5374f5e27a9951ffda409bf7003631c7a36cc486c822e2` |
| [`networks/host-name.descriptor`](networks/host-name.descriptor) | host-name, domain, dns | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f7ceb5c4678d2714a01ff9d0c5de6e68b9b330d8af0b3dced2cb4ed3fc0fc927` |
| [`networks/proof-of-work.descriptor`](networks/proof-of-work.descriptor) | proof-of-work, pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3c881e93f17be90832122b8d6ccd18d45f40ec6dec6fead24786d6cb2a50e283` |
| [`opinion_types/celaut-node-fault.descriptor`](opinion_types/celaut-node-fault.descriptor) | celaut-node-fault, fault report | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bc324a41e698f2a0066f7763afe0971cb9eabc667852f3ac8ba878381256d70c` |
| [`opinion_types/celaut-node-locator.descriptor`](opinion_types/celaut-node-locator.descriptor) | celaut-node-locator, locator, peer source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6325fc52aa5ec4bf9fef38d510b20721c596bee66a1416e731ab02b9f41e6999` |
| [`opinion_types/celaut-node.descriptor`](opinion_types/celaut-node.descriptor) | celaut-node, node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:18c3be0128109b23e0b3908f44312f624ee4c24202c8a300b0625849c6f30597` |
| [`opinion_types/descriptor-subset.descriptor`](opinion_types/descriptor-subset.descriptor) | descriptor-subset, subset | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:39f26079574dd4cf953eb924a742e1ea4a19e847b361abd081af75c7942c91b1` |
| [`opinion_types/descriptor-synonym.descriptor`](opinion_types/descriptor-synonym.descriptor) | descriptor-synonym, synonym | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d594c02fec900437f497087b93987154ba531f74e18d63ce1f4728b6618bb19f` |
| [`opinion_types/plain-text.descriptor`](opinion_types/plain-text.descriptor) | plain-text, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a5fa1430ed442bb73803c648dc36cba4e29f569dd2bf95b2606434e6bcfebfc0` |
| [`policies/api_slot/access.descriptor`](policies/api_slot/access.descriptor) | access | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d12bd60dea79f8b7bc3d55b09d7da542a2017536bedb2878bb99b96cbcbce6c8` |
| [`policies/api_slot/tunnel_auth.descriptor`](policies/api_slot/tunnel_auth.descriptor) | tunnel_auth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2c48250aaa336da30589209bdd4520ee724b882cb491ddfbaf724ba45bbd583c` |
| [`policies/api_slot/wake.descriptor`](policies/api_slot/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6e1bc813aeec0f50a7fbd69d7d4be8824f86c058f6d5eca51893ec13bef7c97f` |
| [`policies/balance_statement_request/remaining-hops.descriptor`](policies/balance_statement_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96d5f9e7f7dd6fa4f22e7e6d49cc1a1fc05443f188dbce1bd98d4822b6563ef4` |
| [`policies/configuration/device-selection.descriptor`](policies/configuration/device-selection.descriptor) | device-selection | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e7a05cb411fcfacc5f3b2366d724b65b762ff978318d910985f83d4827150c10` |
| [`policies/configuration/instance-name.descriptor`](policies/configuration/instance-name.descriptor) | instance-name | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:877482bea53029c54fb6263499ae89bc9479a2669f5efffa7c8a9f95ae47d0f9` |
| [`policies/container_init/config-file.descriptor`](policies/container_init/config-file.descriptor) | config-file, configuration file, __config__ | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:39e5958f343512ca42bba71d9f4994838f09058510ea9c1064f7eff52101502c` |
| [`policies/container_init/guest-kernel.descriptor`](policies/container_init/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:53761c8af428acad25b601f9dc4acda790e10bab561f6fdc03919377104675e6` |
| [`policies/container_init/notice.descriptor`](policies/container_init/notice.descriptor) | notice, stop notice, hibernate notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:58db9586c1c35a35457b3adb3b3079e511d861b3eebfa309e221ab8f90481c20` |
| [`policies/device/attach.descriptor`](policies/device/attach.descriptor) | attach | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d06da8aa100fb1b28fcdbabe2bd17ed1310911bfe5a05b59831e81e73bbf23e` |
| [`policies/device/bitstream.descriptor`](policies/device/bitstream.descriptor) | bitstream, fpga | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:752d34cccdc1d16bb7e4816f184ef377bbfac2d642fb73513f2c606f6571245d` |
| [`policies/device/detach-notice.descriptor`](policies/device/detach-notice.descriptor) | detach-notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7f9c1700eeda3b7340fd6121e54b909fda2d5fad655df125ccca85fd69995220` |
| [`policies/device/link.descriptor`](policies/device/link.descriptor) | link | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f5741fd7f8b28210fd1983b641587af378661ba133fca6ecbe5368a4a6df0f52` |
| [`policies/filesystem_entry/share.descriptor`](policies/filesystem_entry/share.descriptor) | share | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b526fa4a40b2545524a31055d39829868f566ffdf8d7804f56a1ae3a5e681186` |
| [`policies/filesystem_root/entry_metadata.descriptor`](policies/filesystem_root/entry_metadata.descriptor) | entry_metadata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:70979e10d6709c5019a1d96b3ce9c49346fadc580308e00547556209a7795139` |
| [`policies/filesystem_root/read_mode.descriptor`](policies/filesystem_root/read_mode.descriptor) | read_mode | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4a376adec65557ee6259bd014b3bfb9845a618eac25ce393c8206c1a95d4adba` |
| [`policies/network/template.descriptor`](policies/network/template.descriptor) | template | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:01e77714275dc361ca539d1b45de1fad328e6c00355288e8966e68722344a93e` |
| [`policies/recursion_guard/remaining-hops.descriptor`](policies/recursion_guard/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96d5f9e7f7dd6fa4f22e7e6d49cc1a1fc05443f188dbce1bd98d4822b6563ef4` |
| [`policies/tunnel_request/receipts.descriptor`](policies/tunnel_request/receipts.descriptor) | receipts, tunnel receipts, checkpoints | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6b9038d0e7759480a8bc683c7ee4e614fae94ccb6a2b6ca8fcb1863d5d36e3ea` |
| [`policies/tunnel_request/remaining-hops.descriptor`](policies/tunnel_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96d5f9e7f7dd6fa4f22e7e6d49cc1a1fc05443f188dbce1bd98d4822b6563ef4` |
| [`prices/node/build.descriptor`](prices/node/build.descriptor) | build, build_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:485be6fd4aa44cd197b5e82b3ec0f954d07308aae49b260fe4599f4df95b93cd` |
| [`prices/node/cpu-time.descriptor`](prices/node/cpu-time.descriptor) | cpu-time, cpu_mu_per_vcpu_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:536bc7fe470d212b2acaad50f8429cb5c75527c6c84019c8d1a1fbbbaf77f2c9` |
| [`prices/node/device-time.descriptor`](prices/node/device-time.descriptor) | device-time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e5a4b0475d9b62b811d13a62609433b2d7773b195d8553cfa41538dc437a1592` |
| [`prices/node/disk-time.descriptor`](prices/node/disk-time.descriptor) | disk-time, disk_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3c6750479f6da89bb0b6841d34c1955005a02037f6f61a0c7a05be410a4fe7f7` |
| [`prices/node/kept-state.descriptor`](prices/node/kept-state.descriptor) | kept-state, hibernated disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:261891018a49664bd4040e95b74760d2f36ed58e28fe00755bfbca146a5c9f0b` |
| [`prices/node/memory-time.descriptor`](prices/node/memory-time.descriptor) | memory-time, ram_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a887f6898181295c1a7d9d5972418cc6b22d2c041e65d5fbd13967cae98e60e9` |
| [`prices/node/modify-resources.descriptor`](prices/node/modify-resources.descriptor) | modify-resources, modify_resources_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d41b72082114820d401e522c7daa9be25491ca624ab543632f0e970bf50c620a` |
| [`prices/node/network-bytes.descriptor`](prices/node/network-bytes.descriptor) | network-bytes, net_mu_per_gib | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:26714f98bd0b11acaff8b91f1f0b192fa9c6ed3ea5448a89627a9ec72b8e09cd` |
| [`prices/node/statement-query.descriptor`](prices/node/statement-query.descriptor) | statement-query, statement_query_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d67ea1bfed8298e887645c49c86ec5e02f4cd9d8b05df9d76cf4dc4ca00a8649` |
| [`prices/node/statement-row.descriptor`](prices/node/statement-row.descriptor) | statement-row, statement_row_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:515a23f9452f04ee6dbed10abc6e5e56342882c2fc22bd5736ba61095a0c9f1f` |
| [`prices/node/tunnel-open.descriptor`](prices/node/tunnel-open.descriptor) | tunnel-open, tunnel_open_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3cb31e431b6f599b6a4b3de9b73fa11db0265188cb40d450457edb7f01001efa` |
| [`prices/service/call.descriptor`](prices/service/call.descriptor) | call, mu_per_call | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f26084f4248d8c1cfe4ce7193d2de8b46d0dd0ce37f45a164bf5368cefff5b74` |
| [`prices/service/unlimited-hour.descriptor`](prices/service/unlimited-hour.descriptor) | unlimited-hour, mu_per_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0f1054354e20b53cb500cd775884421f038fbb7731f41e37ca7ae73c56a69cea` |
| [`proof_of_work/blake2b-trailing-zeros.descriptor`](proof_of_work/blake2b-trailing-zeros.descriptor) | blake2b-trailing-zeros, blake2b | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:642b8c71ab32ad6db826df041113e80cc280856ec0d3c000f6b6b4ee79f238ef` |
| [`proof_of_work/leading-zero-bits.descriptor`](proof_of_work/leading-zero-bits.descriptor) | leading-zero-bits | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5aa470c1ec5901f08c3e5362abcfb4c949cb1873f2bb2dc800b7b31c0312936e` |
| [`protocols/address/bee-rpc.descriptor`](protocols/address/bee-rpc.descriptor) | bee-rpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:74dab11bd11f38668efdc7b88ff2fa6a7d0bac0d299bc282e4668c4c2f4c0406` |
| [`protocols/address/celaut-chat.descriptor`](protocols/address/celaut-chat.descriptor) | celaut-chat | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c1dd585157ede1c2e05184ae34aab1125f2dd5e359016ef3cd3a84259ed2d6be` |
| [`protocols/address/celaut-gateway.descriptor`](protocols/address/celaut-gateway.descriptor) | celaut-gateway | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c37c0004031adb4086755c756ecb64736ec9f4c8f0862cd47a6eb2e6b5f0cc07` |
| [`protocols/address/celaut-observe.descriptor`](protocols/address/celaut-observe.descriptor) | celaut-observe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed96f39ad86f9a8428b423be1b1aec338aa2fca2be3f87c53f661eed9242fa63` |
| [`protocols/address/ergo-p2p.descriptor`](protocols/address/ergo-p2p.descriptor) | ergo-p2p | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d95bb08e7329ecc2d0a4d49024423bdffc9771e85e0e5c54077b265f8a3daedc` |
| [`protocols/address/ergo-rest.descriptor`](protocols/address/ergo-rest.descriptor) | ergo-rest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cca9110af985f63a73d3d60a2e725696e939e4765e75982b1f4811f06c873cea` |
| [`protocols/address/grpc.descriptor`](protocols/address/grpc.descriptor) | grpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bf7ab0f2c4e3c5f9bcb4c706d70ab1b971ec814074978175ed566f471f823aea` |
| [`protocols/address/http2.descriptor`](protocols/address/http2.descriptor) | http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4e56d3ab6bb15944bdeb6680fd88119bb668b2dff7e66456a49aff3f20c5eaff` |
| [`protocols/address/tcp.descriptor`](protocols/address/tcp.descriptor) | tcp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:21e6066aa772e0821103d6e44ba61f3d9d72aeee3da8de9c0146e73704df45ae` |
| [`protocols/address/tls.descriptor`](protocols/address/tls.descriptor) | tls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cbfe3b82f0890ef48067dd9cc31024251324757ede59dc65860d248a0fa806de` |
| [`protocols/address/tor-onion-v3.descriptor`](protocols/address/tor-onion-v3.descriptor) | tor-onion-v3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:035dd7b8851a03fc57f39833cd9db177529a763b457e3da046428e2195957082` |
| [`protocols/address/udp.descriptor`](protocols/address/udp.descriptor) | udp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d04d8950a817b3b68c36f503d25d0cb307e27bc2a5c37b95db04b4ba90bc6455` |
| [`quantities/benchmarks/float-ops.descriptor`](quantities/benchmarks/float-ops.descriptor) | float-ops, flt_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1953c8fa09a70bb18550650ede09d8bd0ffb457f8c7ea56824c851ce306de13c` |
| [`quantities/benchmarks/int-ops.descriptor`](quantities/benchmarks/int-ops.descriptor) | int-ops, int_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:09025e5d2c973842faeabe0de35b22c15cccb11942e97e377a58a3831a88ec0b` |
| [`quantities/benchmarks/memory-bandwidth-1gib.descriptor`](quantities/benchmarks/memory-bandwidth-1gib.descriptor) | memory-bandwidth-1gib, mem_bandwidth_1gib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:131d941c1d4c220925e2b53dd9f1ea4af1f25ec97963fa1672f7475f994943d9` |
| [`quantities/benchmarks/memory-bandwidth-256mib.descriptor`](quantities/benchmarks/memory-bandwidth-256mib.descriptor) | memory-bandwidth-256mib, mem_bandwidth_256mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9bcec9c4abd6f972b34fda83e251d4aa53f394fd6ce7db518bdead1312926a1b` |
| [`quantities/benchmarks/memory-bandwidth-64mib.descriptor`](quantities/benchmarks/memory-bandwidth-64mib.descriptor) | memory-bandwidth-64mib, mem_bandwidth_64mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8e70a364c4960da69a7abf9c1a6964172e017d90d494a7b8ca68f9e5812da05b` |
| [`quantities/benchmarks/sha256-hashes.descriptor`](quantities/benchmarks/sha256-hashes.descriptor) | sha256-hashes, sha256_hashes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:92e726bdc9360adfbcda4d5b22b56f8e963c9c2edaeb9e6f9039b81178b18212` |
| [`quantities/resources/cpu.descriptor`](quantities/resources/cpu.descriptor) | cpu, vcpu, cores | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e73b1acbdf12994685529f56a7029f65520ab82d515b68f7ad43c3e80b21e8d5` |
| [`quantities/resources/device-memory.descriptor`](quantities/resources/device-memory.descriptor) | device-memory, vram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4edd828e34064e43ec89eeb2298dbbb34da29dad30cbad7e4f8153e289884c88` |
| [`quantities/resources/disk.descriptor`](quantities/resources/disk.descriptor) | disk, disk space, root filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:996431dce7d16032cc881a7ecd43b54e4585bb222e7a0cd35384b5e596d13671` |
| [`quantities/resources/memory.descriptor`](quantities/resources/memory.descriptor) | memory, ram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fdffa88300c0b0f16764b189c5c93c611f0f792e3e8545b042e976e459119d5d` |
| [`schemas/celaut.Amount.descriptor`](schemas/celaut.Amount.descriptor) | celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7e35533d18da4dae55e132598d0004dd62b01e34fe671c6c6f595c39e1285b8b` |
| [`schemas/celaut.ArchitectureResources.descriptor`](schemas/celaut.ArchitectureResources.descriptor) | celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1596128eef808060d932214e17e4d727e0786153b63cd57a7bfb62849576f19e` |
| [`schemas/celaut.BalanceMovement.descriptor`](schemas/celaut.BalanceMovement.descriptor) | celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f74152f35122ad37ac2c557dd7ec47336bee4c68cb53e88267c0966e30296d80` |
| [`schemas/celaut.BalanceStatement.descriptor`](schemas/celaut.BalanceStatement.descriptor) | celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8af734cbdb0723028450d58dcbbe1656f2d6c78ee9aaeb308694443a74a59ddb` |
| [`schemas/celaut.BytesKeyValue.descriptor`](schemas/celaut.BytesKeyValue.descriptor) | celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:623e1f3b616e581c5f51bb3d8fc9ffc9e4039a6c97500e2f21335c0e4740cd40` |
| [`schemas/celaut.Client.descriptor`](schemas/celaut.Client.descriptor) | celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6e76ae0326cb1e2fb86b7253cfd4a95ee419e3dd598e822aaa9af46636a781c4` |
| [`schemas/celaut.Contract.descriptor`](schemas/celaut.Contract.descriptor) | celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:505995b73e5e6dc912ee345f5b725f31f3d9190f4ba3453bde9b765d07bd73fb` |
| [`schemas/celaut.ContractRate.descriptor`](schemas/celaut.ContractRate.descriptor) | celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5ab2f4bf2ab40ffb66f3699b19253124c4e47bf711abe0ec252ecae405f4957a` |
| [`schemas/celaut.Descriptor.descriptor`](schemas/celaut.Descriptor.descriptor) | celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:907eaa556bbe940d9a567fde4edd5c1a1f3f84a7be30803d1d80eb5c59acf571` |
| [`schemas/celaut.DescriptorKeyValue.descriptor`](schemas/celaut.DescriptorKeyValue.descriptor) | celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d282ebebf48fa5f010972ce11afd200b61ef1d0fe0c44e1072b7b36876c29638` |
| [`schemas/celaut.Device.descriptor`](schemas/celaut.Device.descriptor) | celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c2198b13bc59a42b15cba1d5faca64e50146d64ea756ba96591f77739ae4e358` |
| [`schemas/celaut.EstimatedCost.descriptor`](schemas/celaut.EstimatedCost.descriptor) | celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f45f0292a0c331538c536d9163364465cd96f686735559060b9e4bc06817a2c7` |
| [`schemas/celaut.EventChain.descriptor`](schemas/celaut.EventChain.descriptor) | celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e34fd0db592af7848ce4909e5f09ff83a6c200d273df9e5806536cfd2b0db9e` |
| [`schemas/celaut.FormalPart.descriptor`](schemas/celaut.FormalPart.descriptor) | celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:21dad4533082b5e495821b2a0a1e1560797858efbd16eaf232ed9744bab5f00c` |
| [`schemas/celaut.Hash.descriptor`](schemas/celaut.Hash.descriptor) | celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a05135cda23d58d1fd6125fbcee69acc61337fed064704d64eccf75a6960bc17` |
| [`schemas/celaut.Layer.descriptor`](schemas/celaut.Layer.descriptor) | celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d6ef4a3591672f6686acbcb6bbe304bcfe13082a35fabea1911d8a9cf8a7d6e6` |
| [`schemas/celaut.Limit.descriptor`](schemas/celaut.Limit.descriptor) | celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0057972e0c3a9d5132f81dbc4289a84204d1660240c16f3083c8918a6cd37349` |
| [`schemas/celaut.Peer.descriptor`](schemas/celaut.Peer.descriptor) | celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2ae80727f8804dc7a83660a02ad19ecc46914d726f03b5622fcbe0619582e03c` |
| [`schemas/celaut.Policy.descriptor`](schemas/celaut.Policy.descriptor) | celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d8cb5b90ddb082a1771294dda17f4442cd959f18087308d648bf976c40d961f7` |
| [`schemas/celaut.Quantity.descriptor`](schemas/celaut.Quantity.descriptor) | celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:03c144c701569fb7b4d2bfe687f9b803b7aec48fb5419f2961901e72d8907430` |
| [`schemas/celaut.Rate.descriptor`](schemas/celaut.Rate.descriptor) | celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:16067d502582f2327b487ccf867ae773752d2f5d47945094e58a4d2048cca66a` |
| [`schemas/celaut.ReputationOpinion.descriptor`](schemas/celaut.ReputationOpinion.descriptor) | celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:12c72c0c8fbead8e06735a586792efc41ce9ce1a3024c864770a45e420c3509c` |
| [`schemas/celaut.ReputationProof.descriptor`](schemas/celaut.ReputationProof.descriptor) | celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f9752bb580b6f3756df68f015fda9896d79441cd3515965fe8bc3fd7a206cd0d` |
| [`schemas/celaut.Service.Api.Slot.descriptor`](schemas/celaut.Service.Api.Slot.descriptor) | celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d6c355348f07bfe91ad472fea805ae57e7c6a8776843390fdd9e6923669258d0` |
| [`schemas/celaut.Service.Api.descriptor`](schemas/celaut.Service.Api.descriptor) | celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cf0c1c839f96d2664c0ae3d868d1bdf71e8555c3c2d29a58b267b98291336bb2` |
| [`schemas/celaut.Service.Container.Init.descriptor`](schemas/celaut.Service.Container.Init.descriptor) | celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bcb3042f16fd75e94e6f1240f3f6f42d533c5dcb320c25e935a4421062dc9a2e` |
| [`schemas/celaut.Service.Container.Resources.descriptor`](schemas/celaut.Service.Container.Resources.descriptor) | celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f3eca770e5a0155a4439041dc57238f202aae2004f4bdfa295638efe41aa9ce4` |
| [`schemas/celaut.Service.Container.descriptor`](schemas/celaut.Service.Container.descriptor) | celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06839e00f1bc30c1b941cd1b8772b770951a13fc5c32f424ae4ce0b0daaed63c` |
| [`schemas/celaut.Service.Network.descriptor`](schemas/celaut.Service.Network.descriptor) | celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:af3b444a9bfdad591f794cf0f843401ab5d1c1949a892b2ab27cad979b078804` |
| [`schemas/celaut.Service.descriptor`](schemas/celaut.Service.descriptor) | celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96a9639f923ed3bd988a6b680b6862b91d74f35e55be7914c19153a18c7b1cb6` |
| [`schemas/celaut.Signed.descriptor`](schemas/celaut.Signed.descriptor) | celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a0b92313c8599f889c23b4deedf5b323b249707712e9ada4d69fbbd61593dc50` |
| [`schemas/celaut.StartReceipt.descriptor`](schemas/celaut.StartReceipt.descriptor) | celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:88d9bd1599829b1d87fab09072251245c38b24057d29014ee973011524972456` |
| [`schemas/celaut.TunnelCheckpoint.descriptor`](schemas/celaut.TunnelCheckpoint.descriptor) | celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bfba652c838ef05a8fe87fce480aac0ec7c5158968d707210f71cb435376ead6` |
| [`schemas/celaut.Uri.descriptor`](schemas/celaut.Uri.descriptor) | celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bcec3cb45917bc4affc2bb08fbddde8def7824226e6b665df483022660a90012` |
| [`schemas/celaut.chat.ChatEntry.descriptor`](schemas/celaut.chat.ChatEntry.descriptor) | celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:50eb8d396c9bbe9f5061b11245810a1b82def6d6b3d6ca2e9880094f524809c9` |
| [`schemas/celaut.observe.ObserveCheckpoint.descriptor`](schemas/celaut.observe.ObserveCheckpoint.descriptor) | celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:127116d8145b3ab0c94b7c13a11b15deb767bdadfd7961d7bdb4446942849706` |
| [`signatures/schemes/ed25519.descriptor`](signatures/schemes/ed25519.descriptor) | ed25519 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:46b0bc1b28bec140e5772c6a1bb10726cc210477132d7cd2a72d3b4366caae6c` |
| [`signatures/schemes/ml-dsa-87.descriptor`](signatures/schemes/ml-dsa-87.descriptor) | ml-dsa-87, ml-dsa, fips-204, dilithium | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7bad9bb1a6c407356c2d338e098b4b98c0690ed819f5ab0d324036cf97829214` |
| [`terms/conditions/closed-growth.descriptor`](terms/conditions/closed-growth.descriptor) | closed-growth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f6cc1f374b2eb2c054311ce46c3f724e83074896d2ec3f942d18cdebbaa995fe` |
| [`terms/conditions/disk-over-at-most.descriptor`](terms/conditions/disk-over-at-most.descriptor) | disk-over-at-most | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6547b696fe2e6abcbd89b7d47cb1822630dd2d114983c9924bb336e99ee55535` |
| [`terms/conditions/hibernated-reclaim.descriptor`](terms/conditions/hibernated-reclaim.descriptor) | hibernated-reclaim | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a8093d4f901c41979b19cb4cad4b7ef88520fc9c2e74f0df129ac6c21914ebcf` |
| [`terms/conditions/on-close.descriptor`](terms/conditions/on-close.descriptor) | on-close, on_close | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9d7eebca4b2ffc28c1665f5a66fee7538e1daf61f68f78486150ccdaf33bdb8e` |
| [`terms/conditions/scarcity-curve.descriptor`](terms/conditions/scarcity-curve.descriptor) | scarcity-curve, scarcity_curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90314da368832c6fe53f1d013448a522e1629f8fe57cb37bd5736edb783e6ed9` |
| [`terms/conditions/schedule.descriptor`](terms/conditions/schedule.descriptor) | schedule, activity window | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1bafdb542e0842f402afb6e9b3ce906ebad88f4459680913a737b0070f6b3df0` |
| [`terms/promises/device-wipe.descriptor`](terms/promises/device-wipe.descriptor) | device-wipe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ab8261e16e4a7a6047e416f3034551445f03c88d20d038838ac4c0e7cf2ba50b` |
| [`terms/promises/free-below-load.descriptor`](terms/promises/free-below-load.descriptor) | free-below-load, free_while_scarcity_below | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c2d47904fe99947ac7bc4b996fdf75d5c847cc9b4f775cf477be48aaf8288b19` |
| [`terms/promises/hibernated-grace.descriptor`](terms/promises/hibernated-grace.descriptor) | hibernated-grace, suspended_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:11d1c395a9e0aa2d6229603084f9cc671e694bd8b4d33b733ff1f9834c626d1f` |
| [`terms/promises/launch-load.descriptor`](terms/promises/launch-load.descriptor) | launch-load, launch_scarcity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:004eb0864ecacd7689db9c06313938ede198dac3b5ffc564cbeda13e26c8e0af` |
| [`terms/promises/new-client-credit.descriptor`](terms/promises/new-client-credit.descriptor) | new-client-credit, credit_mu_per_new_client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:111ccc74e6be535902453722f7934f6aefdcb7067782f1328ffb52d85d1ef338` |
| [`terms/promises/price-bound.descriptor`](terms/promises/price-bound.descriptor) | price-bound, price_bounded, price_volatility | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b787953b7623507b3be67f1055217101f7f73af0aa47730f562534da151b20c` |
| [`terms/promises/scarcity-max.descriptor`](terms/promises/scarcity-max.descriptor) | scarcity-max, scarcity_max_multiplier | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:62562dcefbd273f505bc649a7c677c94eb3f227722f66468ffbdba8b16b4179b` |
| [`terms/promises/share-cost.descriptor`](terms/promises/share-cost.descriptor) | share-cost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d4fa8545a20fa7d21ee084ee7911a4dd2ef0f93419d61e75f09761b97835dad` |
| [`terms/promises/share-lifetime.descriptor`](terms/promises/share-lifetime.descriptor) | share-lifetime | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f3ad85624e8faf86c4eb804ba2daee027825b125e02fa589834493d63561f9c4` |
| [`terms/promises/statement-retention.descriptor`](terms/promises/statement-retention.descriptor) | statement-retention, retention_days | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:98b778dc9227f9624155c047a717c1b987580a6f85826dddc61bbdef955822a3` |
| [`terms/promises/stop-notice.descriptor`](terms/promises/stop-notice.descriptor) | stop-notice, stop_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:305967d5e96fbc7ebc578e7f9560134fe4846ef1d51e168f0418d056d6295d2b` |
| [`terms/promises/wake-failure-grace.descriptor`](terms/promises/wake-failure-grace.descriptor) | wake-failure-grace, revive_failure_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0f59f7041f0b256ca53759715f3630d7e17ae01515f1d8a2efc6980ee1452b58` |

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
