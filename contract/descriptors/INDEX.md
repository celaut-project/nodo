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
| [`architectures/linux-amd64.descriptor`](architectures/linux-amd64.descriptor) | linux-amd64, linux/amd64, amd64, x86_64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3ad6a674c1c82f9b624f70fedde0cb1d17cc0c37e7a9b733df3c825f23941fec` |
| [`architectures/linux-arm64-any-page.descriptor`](architectures/linux-arm64-any-page.descriptor) | linux-arm64-any-page, linux/arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:14c6c95fcf49754dc6e8b71096811d7053027bbaedb2d1156de29970577a6d76` |
| [`architectures/linux-arm64.descriptor`](architectures/linux-arm64.descriptor) | linux-arm64, linux/arm64, arm64, aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:59ae68e1a9eb70f0db1ea181a5c45bdcee028e9b1684c878919e2f6988d9db07` |
| [`balance_movements/build.descriptor`](balance_movements/build.descriptor) | build | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:075d64c1c6e3d1ddee90ad395eafe7755a3c92905293427588695e753ff8cca6` |
| [`balance_movements/child-bound.descriptor`](balance_movements/child-bound.descriptor) | child-bound, child bound | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e05a32a943fcca015d3ee6f81ed48ab44238eed8de8b2fbba0fef554d0172863` |
| [`balance_movements/child-start.descriptor`](balance_movements/child-start.descriptor) | child-start, child start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a25e2de55ca7018cc706acfd5918a2cec0b17729849ca42bd8accd3005c02531` |
| [`balance_movements/credit.descriptor`](balance_movements/credit.descriptor) | credit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4918af951ec16bda4fb7ced203943ad2c4e55a11145b4758e07f7ca81da35cef` |
| [`balance_movements/debit.descriptor`](balance_movements/debit.descriptor) | debit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a2d91f33c12f551bb021f2ab037685fa5e8911848e858788832fd3691c991f8f` |
| [`balance_movements/deposit.descriptor`](balance_movements/deposit.descriptor) | deposit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f4cf268471d67a9f185f95977f9e0362f7f9405afd4e0f3b7cda48ff568927d9` |
| [`balance_movements/hibernate.descriptor`](balance_movements/hibernate.descriptor) | hibernate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:653624b9a1697d273fc0a5fd21b7b9ef10d98613234b7384fc1fd016d3ad0582` |
| [`balance_movements/maintenance.descriptor`](balance_movements/maintenance.descriptor) | maintenance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a7521be9d8c894dce96a9ef1906a8b973af7847db4e44bc05d10bbadeb6d86d4` |
| [`balance_movements/refund.descriptor`](balance_movements/refund.descriptor) | refund | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5807f649b7b2332ba08f68a7f8159368765f9d1f15f46bb1c9f2b1696138996a` |
| [`balance_movements/resource-change.descriptor`](balance_movements/resource-change.descriptor) | resource-change, resource change | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c3def69558efd57ca50b498305bf2b73ae9ccb06d23619fff625443809934232` |
| [`balance_movements/start.descriptor`](balance_movements/start.descriptor) | start | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:342d2c1baa36d521914b66caf63feb3a16f3727d237c0d8c0166368db082a6b2` |
| [`balance_movements/statement-query.descriptor`](balance_movements/statement-query.descriptor) | statement-query, statement query | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce2f520e41e361b5baecd9e06802ef4cb5ee88b809ced77dc2027e59292e33da` |
| [`balance_movements/stop.descriptor`](balance_movements/stop.descriptor) | stop | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1e974b1b2bce3ca39f064787aaf1240beccac66041d5b782f29710922f9a08a6` |
| [`balance_movements/top-up.descriptor`](balance_movements/top-up.descriptor) | top-up, top up | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c47d456af59610663fbf3e27db0d9de92bc0db936f9a211d3250ce9e80e51c65` |
| [`balance_movements/tunnel.descriptor`](balance_movements/tunnel.descriptor) | tunnel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:51fb55553efaf5cb89b7bd09a26209ae0bcc63bc5651100242aa120cbbb89f69` |
| [`balance_movements/wake.descriptor`](balance_movements/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5769673bb0ddd6da1f33134f58d8687fab8cca6a4902ede16c49db53e8541a14` |
| [`balance_movements/withdrawal.descriptor`](balance_movements/withdrawal.descriptor) | withdrawal | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:676d4e0ce065254a309900ef958b4d872d3b8a51a00380d1cccb6ccfe40d73c2` |
| [`classes/architecture.descriptor`](classes/architecture.descriptor) | architecture, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5abd93b8cd04dfb51437ef53a53f63626c12cbf7fcac68ec689c990a740e7130` |
| [`classes/benchmark.descriptor`](classes/benchmark.descriptor) | benchmark, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7a88f3bba741e4358e9b504a613173519ac4fa041b62eec0f7cc9b14cb44b1d4` |
| [`classes/concept.descriptor`](classes/concept.descriptor) | concept, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19a4b3a1b86d450be9fa96c701f147c9a27ac67cc03abbd3d92378e534352dee` |
| [`classes/condition.descriptor`](classes/condition.descriptor) | condition, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9e306411eff600f06f8eee90ca1065feb9582707e91374216823d4f07a305793` |
| [`classes/domain.descriptor`](classes/domain.descriptor) | domain, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:726b8dc510203e39367dd1b55a6a88ec4c26e2cfcb5dc3ba0cbe03f17d957be4` |
| [`classes/fact.descriptor`](classes/fact.descriptor) | fact, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b8a497dda615ca877d6688d78109799f070c72d8d5a4c843357446b0575a50e` |
| [`classes/fault-reason.descriptor`](classes/fault-reason.descriptor) | fault-reason, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:01c3f9b681b629cd9ac81665112f81fe2471728b92b7bbaabbf1f0e10f4c8501` |
| [`classes/format.descriptor`](classes/format.descriptor) | format, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:55141582edd9bca7111f22bb2b46f28fb98924f1926c803f26fa62ad19c629e7` |
| [`classes/layer.descriptor`](classes/layer.descriptor) | layer, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dfc8ff95ee31027f9892eac5cf3833cef422497fa55c988e20da2b73a62f686f` |
| [`classes/ledger.descriptor`](classes/ledger.descriptor) | ledger, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ad49b4733516f24ff75a42317e10bc4475f35abd83271cc339e0ef244427b264` |
| [`classes/lexicon.descriptor`](classes/lexicon.descriptor) | lexicon, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8bb3ee4550ba0fe55e5f3e32e1ba3501e438120a84dcc70e3bad2de703918b3f` |
| [`classes/limit.descriptor`](classes/limit.descriptor) | limit, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed6e1653e618b1ea50ba8efaef05b5e00aa6326d305c773de4a686075235f872` |
| [`classes/movement-kind.descriptor`](classes/movement-kind.descriptor) | movement-kind, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6b91863a15e0cdbe3c231f507d86c8a6e63a728686bfb85ea4eebb6a22d89ab5` |
| [`classes/opinion-type.descriptor`](classes/opinion-type.descriptor) | opinion-type, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1f18a9d0a801dffa894f6698840813fde3c4630579f2b11712370e9f479317d4` |
| [`classes/payment-protocol.descriptor`](classes/payment-protocol.descriptor) | payment-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a2ce569dae8e419dd866679cea4e3f43c975b4616963f8abf1ea42eba1de658c` |
| [`classes/promise.descriptor`](classes/promise.descriptor) | promise, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f6f59740446560d982cb4958c0ab1e8ca797ee9894751d8d92cb014121a1a88d` |
| [`classes/proof-of-work.descriptor`](classes/proof-of-work.descriptor) | proof-of-work, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6dc6f159f75c69029f00d5939d16641254ffa0ca5483eb61a9981b774931e18f` |
| [`classes/rate.descriptor`](classes/rate.descriptor) | rate, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9a781f1a2ccfad111a6ca88e848025cd78eef1fddb7ce86ec596ff4684246d9b` |
| [`classes/reputation-protocol.descriptor`](classes/reputation-protocol.descriptor) | reputation-protocol, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:556d3b1920104c1e1947f467bc47df1ba6a1952971df2eea80b844aec7e95106` |
| [`classes/resource.descriptor`](classes/resource.descriptor) | resource, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8232653a2a61d57f37df47120f96190390712b5cb9a9af90a0e1c8879e6112aa` |
| [`classes/schema.descriptor`](classes/schema.descriptor) | schema, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1b0f7a6767db389ac864500ecf8bc17772b8e22e7eb29bc4cd58fe7737825f23` |
| [`classes/setting.descriptor`](classes/setting.descriptor) | setting, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aa653103ea1baed38f50e650878c9f22e7f26670c3e6d0d6073589ddfd63baa0` |
| [`classes/signature-scheme.descriptor`](classes/signature-scheme.descriptor) | signature-scheme, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:75af7f4e3775120f1ab7f3869d04a01a74d2a6c55b4c624f23d17e9fc4334d70` |
| [`classes/source.descriptor`](classes/source.descriptor) | source, class | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f48989c9cdb149b5fed641b37f7fd7e23b719f89312c2ad21c897e131e32d691` |
| [`concepts/armv8.0-a.descriptor`](concepts/armv8.0-a.descriptor) | armv8.0-a, aarch64-baseline | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:47c36ce6eeeab4fe0ade8fac12635bf19d826989880c8287897cc73d0ad22f9a` |
| [`concepts/bitcoin-proof-of-work.descriptor`](concepts/bitcoin-proof-of-work.descriptor) | bitcoin-proof-of-work, sha256d-pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2873a5c416cb46dd700494c7921f32663104b5c1ea0d4d97b4c612140fb8a185` |
| [`concepts/block-device.descriptor`](concepts/block-device.descriptor) | block-device, disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2fa490cee2fbaa4ef416c071f0b8ae246b550b60248b993ea9434f9192f74477` |
| [`concepts/core.descriptor`](concepts/core.descriptor) | core, virtual cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:014fac97eb34b43f340b07690d19a9a86826beb48ee41fe0a60bc516915bd163` |
| [`concepts/ergo-proof-of-work.descriptor`](concepts/ergo-proof-of-work.descriptor) | ergo-proof-of-work, autolykos2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:53758c091495f40525c25a34bc4cc0736b8d582efc78706ad982c59806923d24` |
| [`concepts/instance.descriptor`](concepts/instance.descriptor) | instance | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1f3eefe35e8837c56810ba3b79e13c577d470b03a35690657ef22d6d6e8611dc` |
| [`concepts/ledger.descriptor`](concepts/ledger.descriptor) | ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:52c9a5996bcca0426271a486426756c806e200fc2f9901db9f481e95650650b7` |
| [`concepts/linux-kernel-image-arm64.descriptor`](concepts/linux-kernel-image-arm64.descriptor) | linux-kernel-image-arm64, image | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e0e8ddec0193810cb5da5402d3e0f76b951a8c76ff37cb0fbddcc07c861b6852` |
| [`concepts/linux-kernel-image-x86-64.descriptor`](concepts/linux-kernel-image-x86-64.descriptor) | linux-kernel-image-x86-64, bzimage | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:90a51a95cc4ca2fcc535cba616cf545a11a55529611da7da2c87fc0a6aed420b` |
| [`concepts/linux-syscalls-aarch64.descriptor`](concepts/linux-syscalls-aarch64.descriptor) | linux-syscalls-aarch64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:43fbae49ac9fa7daf3d8d1b63bccfbf03752e731b612caf68d8209d31c6d407a` |
| [`concepts/linux-syscalls-x86-64.descriptor`](concepts/linux-syscalls-x86-64.descriptor) | linux-syscalls-x86-64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b668c5c62e80cddbe3a2cf0661e7dbf47c5f243c22a04fb686a0403b31545bce` |
| [`concepts/movement.descriptor`](concepts/movement.descriptor) | movement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cfec69eb659dc03c958f4097f9526c88c0032d56b966c11a76f6745e1b4e7307` |
| [`concepts/node.descriptor`](concepts/node.descriptor) | node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0a50168cdfabefa718bf042afaec492956147f54ff0f9a52e67b0c4fc933bb69` |
| [`concepts/pci-function-id.descriptor`](concepts/pci-function-id.descriptor) | pci-function-id, pci-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1b08e2c33edf02f041fb89e6384369740f4334e6af03ef134183f0181df16ba7` |
| [`concepts/ram.descriptor`](concepts/ram.descriptor) | ram, memory | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e38613d3aa38913222430791282812c62ee89690c0274779ce064df414db9c2c` |
| [`concepts/service.descriptor`](concepts/service.descriptor) | service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dadbe38bbf089eed3c994203a074ac01d9179f8a451093136b87d60b91855f5c` |
| [`concepts/usb-device-id.descriptor`](concepts/usb-device-id.descriptor) | usb-device-id, usb-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f7c29bf34532da2763050cd21c5846269fc0a0a1d74e5d923712056c3719ece7` |
| [`concepts/utc.descriptor`](concepts/utc.descriptor) | utc, coordinated universal time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:109cc1e4d02d97dcc7d3d42638e8fef4e84966ce8c6b3618a0a6df1fa0639e32` |
| [`concepts/utf-8.descriptor`](concepts/utf-8.descriptor) | utf-8 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c79fcebaa1109e0ef67d5e78b8afee8af126bf79c2fa2becda32f99c1670ce6` |
| [`concepts/virtual-machine.descriptor`](concepts/virtual-machine.descriptor) | virtual-machine, guest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8e23c6bcdbef05da90e2266becc89b514d05dfb819409c8a35f90a5c8485e962` |
| [`concepts/x86-64-v1.descriptor`](concepts/x86-64-v1.descriptor) | x86-64-v1 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:42e0b00bb492e823bc76de86a0cf47f857074b559153fc08cfcf3373f013beba` |
| [`contracts/payment/bitcoin-p2wpkh.descriptor`](contracts/payment/bitcoin-p2wpkh.descriptor) | bitcoin-p2wpkh | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eda92f7069f3e784f462698ffa65f8adb26e66af1732ade3ce738f602ff693b5` |
| [`contracts/payment/ergo-p2pk.descriptor`](contracts/payment/ergo-p2pk.descriptor) | ergo-p2pk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b62d1fd753aada24f8c79927d81619ee9fdaf2efb41fc7b227cf7c46f37b96e` |
| [`contracts/reputation/ergo-reputation-proof.descriptor`](contracts/reputation/ergo-reputation-proof.descriptor) | ergo-reputation-proof, reputation proof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:44765e2aaa1d604f31ab6fa0914e22cc3096a6f8d79f6f204f43bebde5f56680` |
| [`dependency_sources/service-file.descriptor`](dependency_sources/service-file.descriptor) | service-file, on_filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bec5ce309ecccb55eff8b8cabd207d98a9011a02b431901c29b9b4102158c59d` |
| [`documents/arm-ddi0487a-k.descriptor`](documents/arm-ddi0487a-k.descriptor) | arm-ddi0487a-k | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d7284545bb9c597c6a880bb27ae098572b4c87f36398992874d8cf12b302db30` |
| [`documents/arm-den0022c.descriptor`](documents/arm-den0022c.descriptor) | arm-den0022c | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:810a349f26721ed7d2c46da1908c6aeb3d07ae7903b829c7232d59d495533fdd` |
| [`documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor`](documents/bitcoin-core-28.1-arith_uint256.cpp.descriptor) | bitcoin-core-28.1-arith_uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa15b7d632e7239bb0197610245baeb2005144a7af389f08bb8ba602dc4f5d17` |
| [`documents/bitcoin-core-28.1-chain.cpp.descriptor`](documents/bitcoin-core-28.1-chain.cpp.descriptor) | bitcoin-core-28.1-chain.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b64a8e445e407d021520f0df9bbc6cb10fa798989ff81b05ac6b3e38b6bcf482` |
| [`documents/bitcoin-core-28.1-chainparams.cpp.descriptor`](documents/bitcoin-core-28.1-chainparams.cpp.descriptor) | bitcoin-core-28.1-chainparams.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e25182b3b1ed5fee2bc5372769d44f2a0c5c7dcde1d3fbc19c99e62062bdf76` |
| [`documents/bitcoin-core-28.1-consensus-params.h.descriptor`](documents/bitcoin-core-28.1-consensus-params.h.descriptor) | bitcoin-core-28.1-consensus-params.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed40909532ef6451e0a003f38d5123fd31a1e55a5c55933dad2ba2bcd3770189` |
| [`documents/bitcoin-core-28.1-hash.h.descriptor`](documents/bitcoin-core-28.1-hash.h.descriptor) | bitcoin-core-28.1-hash.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b7d01456517abf36911344064d4ade36e06e30ab0f1d31653f390dedf6261b1` |
| [`documents/bitcoin-core-28.1-pow.cpp.descriptor`](documents/bitcoin-core-28.1-pow.cpp.descriptor) | bitcoin-core-28.1-pow.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e1be0083a8e645a3ee95584df0ce63562a0a383e16f4b627a24a9dd1a3164fca` |
| [`documents/bitcoin-core-28.1-primitives-block.cpp.descriptor`](documents/bitcoin-core-28.1-primitives-block.cpp.descriptor) | bitcoin-core-28.1-primitives-block.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e381dedc920521eb31ae0a1829e927a70c28f2b858b6ed3388175108e5540346` |
| [`documents/bitcoin-core-28.1-primitives-block.h.descriptor`](documents/bitcoin-core-28.1-primitives-block.h.descriptor) | bitcoin-core-28.1-primitives-block.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d84694b710854ab2a11e5745d5445c4bff1ad91f733140edf04a61ac95a7f6e5` |
| [`documents/bitcoin-core-28.1-primitives-transaction.h.descriptor`](documents/bitcoin-core-28.1-primitives-transaction.h.descriptor) | bitcoin-core-28.1-primitives-transaction.h | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5e9cca498dacd1e86220ceae2d1a2ad0f9f91b31e9debca81bcea5934d9a566b` |
| [`documents/bitcoin-core-28.1-signet.cpp.descriptor`](documents/bitcoin-core-28.1-signet.cpp.descriptor) | bitcoin-core-28.1-signet.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06fbb495d1f41c21e7fc776973a0bd09cac2e261be0053326c9745adff5d252e` |
| [`documents/bitcoin-core-28.1-uint256.cpp.descriptor`](documents/bitcoin-core-28.1-uint256.cpp.descriptor) | bitcoin-core-28.1-uint256.cpp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9af743a874f49dec9f4d5c8493ad16b7b316dcce5f317d5ac16a7086230feaaf` |
| [`documents/busybox-1.37.0-linux-amd64.descriptor`](documents/busybox-1.37.0-linux-amd64.descriptor) | busybox-1.37.0-linux-amd64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5c5c21d8ae39b3fdaebd250b12fe60240db381d94721e108efd8e7039967438` |
| [`documents/busybox-1.37.0-linux-arm64.descriptor`](documents/busybox-1.37.0-linux-arm64.descriptor) | busybox-1.37.0-linux-arm64 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:322e9b77b924299be63b175495f7372cdc61531de62d8cd4969067dc9cd89dbc` |
| [`documents/busybox-1.37.0-source.descriptor`](documents/busybox-1.37.0-source.descriptor) | busybox-1.37.0-source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:02f905e0ef7398ecc786a74043d97ba83303fadb8f804eedeae727aec33e9fcf` |
| [`documents/bzip2-1.0.8-manual.descriptor`](documents/bzip2-1.0.8-manual.descriptor) | bzip2-1.0.8-manual | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e64c20e3cb66050811dfcc4ed96a2b14b41fcb3821a1ae70abe09578ae3f9bd3` |
| [`documents/celaut-proto-amount.descriptor`](documents/celaut-proto-amount.descriptor) | celaut-proto-amount, celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f5142de01a4ac56fd0301bece53bb2bce63d391dc76e6f9206395d4e5d9620a9` |
| [`documents/celaut-proto-architecture-resources.descriptor`](documents/celaut-proto-architecture-resources.descriptor) | celaut-proto-architecture-resources, celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:843edf67c2e5b7a795956ababc89e57d8109cb53cf97699cca521f9fdad2ba44` |
| [`documents/celaut-proto-balance-movement.descriptor`](documents/celaut-proto-balance-movement.descriptor) | celaut-proto-balance-movement, celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:00576ae72f327026ab2dcd1a4abbbbe7d0cf31ce59020c9ee225632ec8337c47` |
| [`documents/celaut-proto-balance-statement.descriptor`](documents/celaut-proto-balance-statement.descriptor) | celaut-proto-balance-statement, celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:baf58b3ab5e7a97b04d188a10cb299f4a001f4751048cf330792a110e7e83338` |
| [`documents/celaut-proto-bytes-key-value.descriptor`](documents/celaut-proto-bytes-key-value.descriptor) | celaut-proto-bytes-key-value, celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5200890f0a6919df6efa4e28f3e0e39e36c7bd184a9cfd1ecf2f047337c46691` |
| [`documents/celaut-proto-client.descriptor`](documents/celaut-proto-client.descriptor) | celaut-proto-client, celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a1c27111e50ffb103d1456eeea5b341747b0662cdc76d2c648453ef33a75a1d0` |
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
| [`documents/rfc-5234.descriptor`](documents/rfc-5234.descriptor) | rfc-5234 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fa6a37c6cfb7d5f04c244485d92529eb34e0013b00a6fe74db9510a5e93c39d9` |
| [`documents/rfc-5322.descriptor`](documents/rfc-5322.descriptor) | rfc-5322 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ba6b3299142c501cac6041f47fb14b52f98bef00f39aa322951a9fc5965f9b84` |
| [`documents/rfc-7405.descriptor`](documents/rfc-7405.descriptor) | rfc-7405 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:56aff31c14d342d24a921494d30fa684966a7fd70dedadea2ff23e537cfcfc40` |
| [`documents/rfc-768.descriptor`](documents/rfc-768.descriptor) | rfc-768 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9c3dac3053f37294c9101baca87365c4bf3c8a6283876c3879e6c30b63c605bf` |
| [`documents/rfc-791.descriptor`](documents/rfc-791.descriptor) | rfc-791 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d535d150c3b24a5146d2021c7c2c82fa6fd88379ff638f2cd24d6a67d87c1d9` |
| [`documents/rfc-8259.descriptor`](documents/rfc-8259.descriptor) | rfc-8259 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3f71a67fd572932a0f52318806c0c457b25a467764047f5477b2b8df64be7dea` |
| [`documents/rfc-8785.descriptor`](documents/rfc-8785.descriptor) | rfc-8785 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:53a4aea1cb1746725d843b45eaa5edb042a936555ed1cd5a5e54c9794fcb67f8` |
| [`documents/rfc-9110.descriptor`](documents/rfc-9110.descriptor) | rfc-9110 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:63ceafe600c05befed88e7f9d7e8a945c4eb765375a3477b78b96d5f512096ab` |
| [`documents/rfc-9112.descriptor`](documents/rfc-9112.descriptor) | rfc-9112 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9225829df2e5ff1ce7b4b64317d24a986361613d278fecc802e1e34077caca62` |
| [`documents/rfc-9113.descriptor`](documents/rfc-9113.descriptor) | rfc-9113 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b78686337b3dae51aa878931f295d60c03bbbc4466d8cbdce0cdf56cdb73ded` |
| [`documents/rfc-9293.descriptor`](documents/rfc-9293.descriptor) | rfc-9293 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e7394ed1fc2a40524b76118935c0cd14d5e48c90ae7a6dde0e2ef5fd1332927b` |
| [`documents/sec1-v2.descriptor`](documents/sec1-v2.descriptor) | sec1-v2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:68d300e7c580572328448d1640dd07cc22b500da9a6ad1d3abea1174598b6c96` |
| [`documents/sigma-6.0.7-colls.descriptor`](documents/sigma-6.0.7-colls.descriptor) | sigma-6.0.7-colls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:58cc44a1cf4646e1eaf9d6673b35d4fcb16b84f48ef59d044cd30daad11f36b7` |
| [`documents/sigma-6.0.7-ergobox.descriptor`](documents/sigma-6.0.7-ergobox.descriptor) | sigma-6.0.7-ergobox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f564ee84d8ce681f4cb1fd3472f2334f5178c29ed5e68fcb610e7f9a07b9594a` |
| [`documents/sigma-6.0.7-ergotree.descriptor`](documents/sigma-6.0.7-ergotree.descriptor) | sigma-6.0.7-ergotree | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cdba1393ba02c92f1ef0bd5858e6f7b6a02b32bfbf6291f8cfd01f6aa9c55b6d` |
| [`documents/stone.descriptor`](documents/stone.descriptor) | stone | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:48d32b7890f788cf6043451c2bdc3d03a323e1ebc3174d7263ad30fbdc82dfcf` |
| [`documents/tis-elf-1.2.descriptor`](documents/tis-elf-1.2.descriptor) | tis-elf-1.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9d7392ad82371d4ad3a243d5b1b0649081677f2c21af0bc6f8537e12373c55e4` |
| [`documents/unicode-18.0.0-unicodedata.descriptor`](documents/unicode-18.0.0-unicodedata.descriptor) | unicode-18.0.0-unicodedata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:888420a8c91946c0a81f0fabc2071617a15b1d3d5317c96849c68a6d94d1fda2` |
| [`documents/usb-2.0-specification.descriptor`](documents/usb-2.0-specification.descriptor) | usb-2.0-specification | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b20fc088ebc9c82c127bcf76fd51b922b89ec022a05add87f67be09b2a096679` |
| [`documents/virtio-1.3.descriptor`](documents/virtio-1.3.descriptor) | virtio-1.3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f7141ab44f00c9e3efc2a920e565ed589b0a7015b6aad5a5c446345696ed808` |
| [`documents/wg21-n4861.descriptor`](documents/wg21-n4861.descriptor) | wg21-n4861 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:545bbb3d89f68a77eed1aca2e71330a990a22418c8569ad3f00c02eaeddb1825` |
| [`documents/yaml-1.2.2.descriptor`](documents/yaml-1.2.2.descriptor) | yaml-1.2.2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19dcfae80992d7de03b3c1efa8180aa127d1f012ef5f6311ec5005045d53622f` |
| [`environment_formats/any.descriptor`](environment_formats/any.descriptor) | any, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8694bd9c2ffc793eb8e7b10314ecb229cd9348340273715bb5e94a66fd5c033b` |
| [`facts/architecture_resources/device-id.descriptor`](facts/architecture_resources/device-id.descriptor) | device-id | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1ffa0209395cfae0f9793ac6c5650d7b0c8cb90763fc4ad3fdad447e37d47b1c` |
| [`facts/architecture_resources/device-links.descriptor`](facts/architecture_resources/device-links.descriptor) | device-links, nvlink | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f463211f4a3ed6c7b6bbe0865802837d44a4bbc874b005de12c49430abd92412` |
| [`facts/architecture_resources/device-place.descriptor`](facts/architecture_resources/device-place.descriptor) | device-place, location | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:44706c6e939e6600f6e7998191a9f4768debc6b6d7a0607af2a0f415c01a6efc` |
| [`facts/architecture_resources/pci-model.descriptor`](facts/architecture_resources/pci-model.descriptor) | pci-model, pci | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:73ae11510741f0530b2ce57dd588e72c9d66356448ec46bebe9b59f383799a0f` |
| [`facts/architecture_resources/usb-model.descriptor`](facts/architecture_resources/usb-model.descriptor) | usb-model, usb | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:db5703d79749f47c5645812a5545c0635ce11430aeab938c0fd3871bc5768d43` |
| [`facts/start_receipt/device-models.descriptor`](facts/start_receipt/device-models.descriptor) | device-models | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5272c6daf70e77f2f329b8291ea237ee6099b5b9d55a32cc2e7a21788e20bae8` |
| [`facts/start_receipt/guest-kernel.descriptor`](facts/start_receipt/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:aefe0bd97e5c117338d12f5afde1642a6f4a455d9e3a382e98cb62d3f8b11cdc` |
| [`facts/uri/address-expiry.descriptor`](facts/uri/address-expiry.descriptor) | address-expiry, expiry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5b08e345113ee8ee69ae9dcc66eb29ee5513aaed447a015343f561bee5c8020` |
| [`fault_reasons/instance-hibernated-unannounced.descriptor`](fault_reasons/instance-hibernated-unannounced.descriptor) | instance-hibernated-unannounced, instance_hibernated_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fb0960f6bbe80162a23ccc49dc299861346b2cfa9b386bef4ef8c43e3ba01fa4` |
| [`fault_reasons/instance-stopped-unannounced.descriptor`](fault_reasons/instance-stopped-unannounced.descriptor) | instance-stopped-unannounced, instance_stopped_unannounced | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ae8d929297b244dac143e0041fb60c68ea00c4c9eb9d9fd6aa772ceb0e69378a` |
| [`fault_reasons/killed-with-mu.descriptor`](fault_reasons/killed-with-mu.descriptor) | killed-with-mu, killed_with_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bec0a0dfeb62ef0ce62d7c0ee881e31aba1afa03a2571cc888e648d3e906b63e` |
| [`fault_reasons/maintenance-overcharged.descriptor`](fault_reasons/maintenance-overcharged.descriptor) | maintenance-overcharged, maintenance_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1c811c97cd3d86e85314cf4569ca44e89ce5753719cf357b27cadb86b239b588` |
| [`fault_reasons/maintenance-while-unreachable.descriptor`](fault_reasons/maintenance-while-unreachable.descriptor) | maintenance-while-unreachable, maintenance_while_unreachable | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4a6a15c86593dfb557f5f454b21bf76e485305b863535fcf2a32e257a9fbd992` |
| [`fault_reasons/statement-contradicts-receipt.descriptor`](fault_reasons/statement-contradicts-receipt.descriptor) | statement-contradicts-receipt, statement_contradicts_receipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9996e1fc65128e9c94a0155439378ca749d4f229c0b5b57ee48cf2722629ee78` |
| [`fault_reasons/statement-inconsistent.descriptor`](fault_reasons/statement-inconsistent.descriptor) | statement-inconsistent, statement_inconsistent | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8758d8dd6c8af9e2ab992e31e969654b84626d98d653baf4f7e385da44c0577f` |
| [`fault_reasons/statement-overcharged.descriptor`](fault_reasons/statement-overcharged.descriptor) | statement-overcharged, statement_overcharged | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:55d7768616c3e77bc11181e2b026a4d620469a05616717173abc9e632e6e51a7` |
| [`ledgers/bitcoin-mainnet.descriptor`](ledgers/bitcoin-mainnet.descriptor) | bitcoin-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c298c3e8ca626ba947ed8ddbb99f60b4282d8e124aa8fd4c7df9ea3d69f06429` |
| [`ledgers/bitcoin-regtest.descriptor`](ledgers/bitcoin-regtest.descriptor) | bitcoin-regtest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8daa89a83ee7f3cc5ec9b0605b86323b9047605ade245ac9252688aa46d24c8d` |
| [`ledgers/bitcoin-signet.descriptor`](ledgers/bitcoin-signet.descriptor) | bitcoin-signet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:cafaaadc8ca1edab9d7726ad5ea80580f6cfedd2ccc73756e91d9a92a47d02a1` |
| [`ledgers/bitcoin-testnet.descriptor`](ledgers/bitcoin-testnet.descriptor) | bitcoin-testnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ceec653e5b8a480adb5d0e7ce1625533d6067d9d2ebfd6fe8aa58cf499681df1` |
| [`ledgers/ergo-mainnet.descriptor`](ledgers/ergo-mainnet.descriptor) | ergo-mainnet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2c65ff3a93227143d724aaad93c1b727f7ae3e02ec8396a42ac7243fbec853b5` |
| [`lexicons/bitcoin-core.descriptor`](lexicons/bitcoin-core.descriptor) | lexicon, bitcoin | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:720ff134d68620f86d8ce65a03948c498784e619911537d1471277df7e4b0ed9` |
| [`lexicons/celaut-core.descriptor`](lexicons/celaut-core.descriptor) | lexicon, celaut | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ae22169dcacb636349822d6e04a0378c02aedce97d98eade048fd605d2aaea60` |
| [`lexicons/cpu-architecture.descriptor`](lexicons/cpu-architecture.descriptor) | lexicon, cpu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b2d91b54e930e83e4f4804093fd3d0398b6c172a7e3bc9c5d4c4278dbcced800` |
| [`lexicons/cryptography.descriptor`](lexicons/cryptography.descriptor) | lexicon, cryptography | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:78b5ce04cd2dc1228084d86fae9114f30565ee8b551da7cee7a8722288f0b4fa` |
| [`lexicons/ergo-sigma.descriptor`](lexicons/ergo-sigma.descriptor) | lexicon, ergo, sigma | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1d68464c29f3644e54917a4914ad37c615dcf28dd5e03875e5be57be612e25f9` |
| [`lexicons/ledger-terms.descriptor`](lexicons/ledger-terms.descriptor) | lexicon, ledger | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:24f90acd355acc7093b090025e21d375be18e328a7c7048e0d4cfbe5c0ab1d04` |
| [`lexicons/linux-abi.descriptor`](lexicons/linux-abi.descriptor) | lexicon, linux, busybox | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5f1330453b846606753ff52b9a381540ef3ec6ba6dcce8b73480ef8552d33c1` |
| [`lexicons/protobuf-encoding.descriptor`](lexicons/protobuf-encoding.descriptor) | lexicon, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7b2bc7cd13721766c1ca524a71160e345b967247b5d7284c09473f81c76901fa` |
| [`lexicons/rpc-serialization.descriptor`](lexicons/rpc-serialization.descriptor) | lexicon, rpc, protobuf | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d274608dfbb90a6a3fdf30ff55314d0485384ed46a554934ab14af459d8206c` |
| [`lexicons/technical-english-core.descriptor`](lexicons/technical-english-core.descriptor) | lexicon | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:616c0173c2a43dc37ef814cbb0dc61dddb73fe1e3d036a58cb4bf3ff66ef26c0` |
| [`lexicons/text-notation.descriptor`](lexicons/text-notation.descriptor) | lexicon, notation | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8f8c22f606cdc285ad8970ded70bc8aaac4ef51ab5db3ea9573f26f26f2ea3d7` |
| [`lexicons/web-formats.descriptor`](lexicons/web-formats.descriptor) | lexicon, web | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6b25d9ca604550ff2ccfd4ff0f1fe5e85e6696900e249d948fda64ca41361e6a` |
| [`limits/calls.descriptor`](limits/calls.descriptor) | calls, rate limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5295d6f80b5bb6f7aae18ef98efe091749b25bfbcb426b98f12103dd2e7d5809` |
| [`limits/chat-message-bytes.descriptor`](limits/chat-message-bytes.descriptor) | chat-message-bytes | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:7362c692664c314491b8625d6b213556bcb53eaaabb65e7d66fa95f824d0a967` |
| [`limits/chat-stored.descriptor`](limits/chat-stored.descriptor) | chat-stored | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a5f9e9eb6b54361f8affc26a0be9dc645cf2ae5ac9e3b1e3153a001580b1f9f6` |
| [`limits/descendant-accounts.descriptor`](limits/descendant-accounts.descriptor) | descendant-accounts | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:dea9486422a4a3782866def2d1161dd0617d6f1b171cfa5345ea93067ba54f83` |
| [`limits/descendant-depth.descriptor`](limits/descendant-depth.descriptor) | descendant-depth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:54178fecb17a6f42738aabdb21c847969323b2db12da0c8728cfc4746cda4990` |
| [`limits/hibernated-disk.descriptor`](limits/hibernated-disk.descriptor) | hibernated-disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6daa7e95b5ea30e91d5aea0065934048d73d5ff9de62475033ebd58ad9bf56b4` |
| [`limits/hibernated-instances.descriptor`](limits/hibernated-instances.descriptor) | hibernated-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b2cd3cb657fabceffc13532a0bfe6e13c05ec6971708f4651a3c53842d9add0b` |
| [`limits/network-bytes-per-day.descriptor`](limits/network-bytes-per-day.descriptor) | network-bytes-per-day | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5b7ba5545af5210f5d0e9208079b991b75a9695d87803ef8b8f919e8390011d3` |
| [`limits/network-rate.descriptor`](limits/network-rate.descriptor) | network-rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9dad37142dfe0c5d3a54b820128e39ca294f2ab17fbeb1d40e206e3c88684ee5` |
| [`limits/recursion-hops.descriptor`](limits/recursion-hops.descriptor) | recursion-hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:daa954212770a592df024a73580106a486d6afc6a37d45381daf22115411f848` |
| [`networks/all-addresses.descriptor`](networks/all-addresses.descriptor) | all-addresses, *, internet | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c0221a07e971b51576084b19a27c4d30f6ce294505e63cbfd0a4d1844fda1067` |
| [`networks/celaut-instances.descriptor`](networks/celaut-instances.descriptor) | celaut-instances | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:81fb24c36c261bbe8604826002f5fc35a0798e248c83d66a1a5f05f5a4d38b62` |
| [`networks/host-name.descriptor`](networks/host-name.descriptor) | host-name, domain, dns | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bac0e7a31a501a8c943c10003d24a28d214f0c08b2c2010823b31e66da563ca9` |
| [`networks/proof-of-work.descriptor`](networks/proof-of-work.descriptor) | proof-of-work, pow | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:93992d7ae77f25d9a0069d1cfd215954be5ce9cbcceaff40d80fb5158615a410` |
| [`opinion_types/celaut-node-fault.descriptor`](opinion_types/celaut-node-fault.descriptor) | celaut-node-fault, fault report | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:42a9e8e2097512a4281960d7d73de3d8c994b42c650387d5bb8a604f81e41079` |
| [`opinion_types/celaut-node-locator.descriptor`](opinion_types/celaut-node-locator.descriptor) | celaut-node-locator, locator, peer source | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f4c21d0aeefad12d0994767fd0fb6598ffc3e509bd248862519e7b68f11a2381` |
| [`opinion_types/celaut-node.descriptor`](opinion_types/celaut-node.descriptor) | celaut-node, node | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6d3f6d341fcaf1ff9b91a28a692ebbe509f3ea9334ee81a77605d833db8b6c7a` |
| [`opinion_types/descriptor-subset.descriptor`](opinion_types/descriptor-subset.descriptor) | descriptor-subset, subset | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:150c9617fb7c230c3a59b575f8389575a8213cefe6f6a37f11d7bbab2293eb74` |
| [`opinion_types/descriptor-synonym.descriptor`](opinion_types/descriptor-synonym.descriptor) | descriptor-synonym, synonym | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19a13723ef5db7d07ff5e3d13ad440671b9697ec009ec9800ef9e40635b7d6b4` |
| [`opinion_types/plain-text.descriptor`](opinion_types/plain-text.descriptor) | plain-text, text | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f539ca83b9dc249238adf4b2315bfdbae995c39de198da255eb178f2ef931d1c` |
| [`policies/api_slot/access.descriptor`](policies/api_slot/access.descriptor) | access | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6aec9dd6e2658bfb56049cda1add8c13fdc4475743baf3774f5c6aac242ece81` |
| [`policies/api_slot/tunnel_auth.descriptor`](policies/api_slot/tunnel_auth.descriptor) | tunnel_auth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e9cd40954d709ea4dcd3b44ee57e8748e187fe5051aaaf016439bf160883e7ab` |
| [`policies/api_slot/wake.descriptor`](policies/api_slot/wake.descriptor) | wake | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b83b34c2e50ce73b7c60651be443ae13c8bd3e7ab37f2bb693c276237e093d2c` |
| [`policies/balance_statement_request/remaining-hops.descriptor`](policies/balance_statement_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5316da6018fb9dd7c710581c23698cdd8fe6f0a337bf2a36f53c1a21eb1b5e74` |
| [`policies/configuration/device-selection.descriptor`](policies/configuration/device-selection.descriptor) | device-selection | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:778c0b7d270cbaa6640ac79cc2d956c4f6b55c04d13d43bb592b99a63bdb1a45` |
| [`policies/configuration/instance-name.descriptor`](policies/configuration/instance-name.descriptor) | instance-name | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1079df969f930b423a41ac4450ddefc5dfa5afdfc6472345fcb8daadf57650e7` |
| [`policies/container_init/config-file.descriptor`](policies/container_init/config-file.descriptor) | config-file, configuration file, __config__ | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:461e2e9a860d0cdd8704192f2fd60c7b9c3544626bb96993e24cac148afc73d3` |
| [`policies/container_init/guest-kernel.descriptor`](policies/container_init/guest-kernel.descriptor) | guest-kernel, kernel | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:96cc2389ec668c5bfb236e83b1662fbae2e7985e1bd36d60c7d7744c4fc13278` |
| [`policies/container_init/notice.descriptor`](policies/container_init/notice.descriptor) | notice, stop notice, hibernate notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2425687feebec6c5d5dd28f55c2aa2341e6ef8ddd67f7059265ff6c69fa2ed3f` |
| [`policies/device/attach.descriptor`](policies/device/attach.descriptor) | attach | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:87228ed14b1a998f76d9d91e88b9b280312368ecb96d26fe71edbadd848591a8` |
| [`policies/device/bitstream.descriptor`](policies/device/bitstream.descriptor) | bitstream, fpga | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ed01b89a6fbc23ea8af2fe373086e9e2c0b49abd8c80bf0ac38ffa00b8f9b494` |
| [`policies/device/detach-notice.descriptor`](policies/device/detach-notice.descriptor) | detach-notice | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8b82d295e83cfee4a17ac9298f882eebe167e462627746cae4fa1cfba13f70c1` |
| [`policies/device/link.descriptor`](policies/device/link.descriptor) | link | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f6251732882e8b32671ded8f3abb4a5a61031b04c1619cb580f46442027612d1` |
| [`policies/filesystem_entry/share.descriptor`](policies/filesystem_entry/share.descriptor) | share | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:819a5b3b1e7530a41e607cf1f252ab92057d87feae692b35c49dafa02e2ddd7a` |
| [`policies/filesystem_root/entry_metadata.descriptor`](policies/filesystem_root/entry_metadata.descriptor) | entry_metadata | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2621e3b3389a2472b559bcf9adca1d37a09ba6fc7738353a537ee48b9ffb9b63` |
| [`policies/filesystem_root/read_mode.descriptor`](policies/filesystem_root/read_mode.descriptor) | read_mode | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3efa75613c357658adb8879452c52935b4fdef89b3e315d4405d7492d0a8902b` |
| [`policies/network/template.descriptor`](policies/network/template.descriptor) | template | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b5c69eaa138f5b4494c8026f7d4da343405b4b7ed72621fdc2e04749cbf4a73b` |
| [`policies/recursion_guard/remaining-hops.descriptor`](policies/recursion_guard/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5316da6018fb9dd7c710581c23698cdd8fe6f0a337bf2a36f53c1a21eb1b5e74` |
| [`policies/tunnel_request/receipts.descriptor`](policies/tunnel_request/receipts.descriptor) | receipts, tunnel receipts, checkpoints | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ce28903c68022f3ae7b76131391eb0ad240243b256087db93d1714cb025634ed` |
| [`policies/tunnel_request/remaining-hops.descriptor`](policies/tunnel_request/remaining-hops.descriptor) | remaining-hops, hops | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5316da6018fb9dd7c710581c23698cdd8fe6f0a337bf2a36f53c1a21eb1b5e74` |
| [`prices/node/build.descriptor`](prices/node/build.descriptor) | build, build_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:47857eca03a11d86969c7a57e60a682e0d359b46a0f82761c8f89751ad3d9067` |
| [`prices/node/cpu-time.descriptor`](prices/node/cpu-time.descriptor) | cpu-time, cpu_mu_per_vcpu_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9ea6deac1abc0614651474dbc273e78364780adeec90a1e8e73695f1c8c6810e` |
| [`prices/node/device-time.descriptor`](prices/node/device-time.descriptor) | device-time | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:e634546786e8c66b649f905c73da76909e407e8f1e120f86efcdd3baa2b5ef14` |
| [`prices/node/disk-time.descriptor`](prices/node/disk-time.descriptor) | disk-time, disk_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d554a97489dae6d51dc967ebc75b35bda830c8bfcdeaa4b12158d4829943a3e` |
| [`prices/node/kept-state.descriptor`](prices/node/kept-state.descriptor) | kept-state, hibernated disk | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3db257e6f7244c8ff29b0ca14a06adae2f771825c75972ee3729d127c3f7da7b` |
| [`prices/node/memory-time.descriptor`](prices/node/memory-time.descriptor) | memory-time, ram_mu_per_gib_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d1922b1178a1d9001cb14f74b3811d3cdef5f3ddf194e221fa5b16d1a1058303` |
| [`prices/node/modify-resources.descriptor`](prices/node/modify-resources.descriptor) | modify-resources, modify_resources_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d9a5730216bad6cd905bd22755bd7290c1d86b36ce8772084a67ce14c7fb2098` |
| [`prices/node/network-bytes.descriptor`](prices/node/network-bytes.descriptor) | network-bytes, net_mu_per_gib | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:eae1eef8f741b5b1bef063a9861356f1a652def6936c62f9ed6f014103af873e` |
| [`prices/node/statement-query.descriptor`](prices/node/statement-query.descriptor) | statement-query, statement_query_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6b2207d4df4d770dec5b64fcf1f4392b818f6f9ad9d35551febc25279b628e73` |
| [`prices/node/statement-row.descriptor`](prices/node/statement-row.descriptor) | statement-row, statement_row_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:755c4611532b0d2c0e7906ab1d2c3c9ce80475074b7c892cd84e315c8aedbd19` |
| [`prices/node/tunnel-open.descriptor`](prices/node/tunnel-open.descriptor) | tunnel-open, tunnel_open_mu | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5dbf50907ea6da456be1f1a9a3140b1a15deea753100ecce4e04aa7c31e4837c` |
| [`prices/service/call.descriptor`](prices/service/call.descriptor) | call, mu_per_call | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3a9c22445f137f98a150251fcfa06f33eed49f5275f1efaea52bc2bbee4e6774` |
| [`prices/service/unlimited-hour.descriptor`](prices/service/unlimited-hour.descriptor) | unlimited-hour, mu_per_hour | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:75541c0f784e62263762b5a0b629f1567227a60fed6b54e1aca4cecf06934ca6` |
| [`proof_of_work/blake2b-trailing-zeros.descriptor`](proof_of_work/blake2b-trailing-zeros.descriptor) | blake2b-trailing-zeros, blake2b | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d528a6d58b90d3817096240078203ad403802623184def6e80503398d4e13c02` |
| [`proof_of_work/leading-zero-bits.descriptor`](proof_of_work/leading-zero-bits.descriptor) | leading-zero-bits | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:46a397b2a88287d46985d4b17a18896411be0e7c912603da7edc48de57b08c0d` |
| [`protocols/address/bee-rpc.descriptor`](protocols/address/bee-rpc.descriptor) | bee-rpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:937942847effd13eb6423fd8afadfeece0165add4ab8571de3708097291d0a6b` |
| [`protocols/address/celaut-gateway.descriptor`](protocols/address/celaut-gateway.descriptor) | celaut-gateway | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:18a5a0f23937d3715fab34e1ef9ef43c9717b2fbb52ca11ff44fed8f0005be85` |
| [`protocols/address/ergo-p2p.descriptor`](protocols/address/ergo-p2p.descriptor) | ergo-p2p | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8f6d02df7cab8a234ed400ba08c6adccf73416d70fff49d259112bf2869887e4` |
| [`protocols/address/ergo-rest.descriptor`](protocols/address/ergo-rest.descriptor) | ergo-rest | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f09d39e43209b9b126065156db410528e5a57b08eae7e3129c15f0841a1bd88d` |
| [`protocols/address/grpc.descriptor`](protocols/address/grpc.descriptor) | grpc | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:34b27750c9db2ef164b029c12d2eadc85579f9fd7e0c8200652dec4c949ca819` |
| [`protocols/address/http2.descriptor`](protocols/address/http2.descriptor) | http2 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:159e10f382cc63a85719b0f5ceb3154504dc712a2a970af007fc82195b53feba` |
| [`protocols/address/tcp.descriptor`](protocols/address/tcp.descriptor) | tcp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:69f020aff66d58cff1d55fb81a4c91fe699edbba7da72087adf03bd426c376bf` |
| [`protocols/address/tls.descriptor`](protocols/address/tls.descriptor) | tls | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d6b4a89e2dac9f8c83edf3f5c40931904fa41463982da14e23367c2aff331e54` |
| [`protocols/address/tor-onion-v3.descriptor`](protocols/address/tor-onion-v3.descriptor) | tor-onion-v3 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4030c9ddfc2bf5f9ce27e511b0ddec2a5010c9acef0c58671de82a1106038743` |
| [`protocols/address/udp.descriptor`](protocols/address/udp.descriptor) | udp | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fd32b641b7054e6270028f7b98f2979acbcb15d88ee2a1f9a8a6a6d5e720a62b` |
| [`quantities/benchmarks/float-ops.descriptor`](quantities/benchmarks/float-ops.descriptor) | float-ops, flt_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c0cc3093589e2aa109f20831ded1bad04ab4433cb7eab6ce1a4ee0a1c825a7ef` |
| [`quantities/benchmarks/int-ops.descriptor`](quantities/benchmarks/int-ops.descriptor) | int-ops, int_ops_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:36d96b346cc1da33b621763a154af428a61d690a5d2d743e1b8dd2c354ee2a88` |
| [`quantities/benchmarks/memory-bandwidth-1gib.descriptor`](quantities/benchmarks/memory-bandwidth-1gib.descriptor) | memory-bandwidth-1gib, mem_bandwidth_1gib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6e076f2fa983a041e8ec441feb2a87bd84657b4d7f8dc133d52be3ac3827e728` |
| [`quantities/benchmarks/memory-bandwidth-256mib.descriptor`](quantities/benchmarks/memory-bandwidth-256mib.descriptor) | memory-bandwidth-256mib, mem_bandwidth_256mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a42bc6918bbdfedbf1ea264a380cf6d451765681e8b084c4f6fea5f9079041e1` |
| [`quantities/benchmarks/memory-bandwidth-64mib.descriptor`](quantities/benchmarks/memory-bandwidth-64mib.descriptor) | memory-bandwidth-64mib, mem_bandwidth_64mib_bytes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c5973a4efa882bbb738c2b7d15c6ad8072b4bbffe66ffc9c8f2ddf5546dd2e98` |
| [`quantities/benchmarks/sha256-hashes.descriptor`](quantities/benchmarks/sha256-hashes.descriptor) | sha256-hashes, sha256_hashes_per_sec | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9a46475e7c4dd119f28ad74e0eb31e73fc1a4c21a96f3d51532457e38ef6c424` |
| [`quantities/resources/cpu.descriptor`](quantities/resources/cpu.descriptor) | cpu, vcpu, cores | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:45bd9d66d6319864465875e3bc25a355bc61c10811be2a28c74f76062026efb6` |
| [`quantities/resources/device-memory.descriptor`](quantities/resources/device-memory.descriptor) | device-memory, vram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a4b4c401d517d3f3fa5565a4fcf3a8929e1ab5d2068c376091c97a9b3b5b16dc` |
| [`quantities/resources/disk.descriptor`](quantities/resources/disk.descriptor) | disk, disk space, root filesystem | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:60d53d816c7dcffb0570bf2010663bfb546c38e8584605fc1cdf9201b1dd0fb3` |
| [`quantities/resources/memory.descriptor`](quantities/resources/memory.descriptor) | memory, ram | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:89ab6b11a2662e0a1152b574b42414fdfc86c634b892adb3799c3fd7527f3701` |
| [`schemas/celaut.Amount.descriptor`](schemas/celaut.Amount.descriptor) | celaut.Amount | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4fe4020fe3e956e4c608df56cd1570ac4de90b81b396f6241212cdc840435c69` |
| [`schemas/celaut.ArchitectureResources.descriptor`](schemas/celaut.ArchitectureResources.descriptor) | celaut.ArchitectureResources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a0c66acf9911563a4a562073de13c6f42834a9f2f2cbfdca1320f6d322bf6d7a` |
| [`schemas/celaut.BalanceMovement.descriptor`](schemas/celaut.BalanceMovement.descriptor) | celaut.BalanceMovement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:6fb455a7ab115fa663070153441f1474f99f98c31736a34c4220c9eb2e05b541` |
| [`schemas/celaut.BalanceStatement.descriptor`](schemas/celaut.BalanceStatement.descriptor) | celaut.BalanceStatement | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5d049b23e26835988cfafefc8b66ae390d713693a64e94c0e79c675f366b3b79` |
| [`schemas/celaut.BytesKeyValue.descriptor`](schemas/celaut.BytesKeyValue.descriptor) | celaut.BytesKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:517ffedaf8fa3007e3f91d3dedf731893434a13fe285701d56250b00b8083de2` |
| [`schemas/celaut.Client.descriptor`](schemas/celaut.Client.descriptor) | celaut.Client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:382f9d48cafc14a7ba90f5e6a1dba7147df169aa7103c99e783ee6b47a4c875a` |
| [`schemas/celaut.Contract.descriptor`](schemas/celaut.Contract.descriptor) | celaut.Contract | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5ad04d4a84b1af0df94779d02fb145aa15588e9a32e15ca4245cd4f8a6d60e4f` |
| [`schemas/celaut.ContractRate.descriptor`](schemas/celaut.ContractRate.descriptor) | celaut.ContractRate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:89735d46425b200013137ea0b477d28965ee67b280db0a73cc4f3fd326e10d5f` |
| [`schemas/celaut.Descriptor.descriptor`](schemas/celaut.Descriptor.descriptor) | celaut.Descriptor | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0b71752eb8283591229f28bafb12801bd9b108b5fc7be4af388d7fd809fa0547` |
| [`schemas/celaut.DescriptorKeyValue.descriptor`](schemas/celaut.DescriptorKeyValue.descriptor) | celaut.DescriptorKeyValue | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:06d1ddf298fe4dc747dc7f8f9c8ab05b94a9eb34484e869284152cf23fb222fa` |
| [`schemas/celaut.Device.descriptor`](schemas/celaut.Device.descriptor) | celaut.Device | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c9ab0ef7f5de13861e1f212b9112b2cb068c8187267ae83997324107ca3fc2ec` |
| [`schemas/celaut.EstimatedCost.descriptor`](schemas/celaut.EstimatedCost.descriptor) | celaut.EstimatedCost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8d3f14858b19f99377073368959e67bec171c9dbc5a05d8f2263596cb93b3062` |
| [`schemas/celaut.EventChain.descriptor`](schemas/celaut.EventChain.descriptor) | celaut.EventChain | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2698e3c7c0749148cf491d520136487f7bb6e094c273f5e28e8ca2fcd913c3bb` |
| [`schemas/celaut.FormalPart.descriptor`](schemas/celaut.FormalPart.descriptor) | celaut.FormalPart | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:f4f9245c084fe55c3a2e190de1e9cce3996df752c4e5847e48da60f6e7f4a4be` |
| [`schemas/celaut.Hash.descriptor`](schemas/celaut.Hash.descriptor) | celaut.Hash | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9d84412d5b21d213edfaa8b24871bf1e7b27d0e429db4868dfe595acf12e5267` |
| [`schemas/celaut.Layer.descriptor`](schemas/celaut.Layer.descriptor) | celaut.Layer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:85c463df085e3ca7b1bed90e8342e94d2714dda51448d372791b593d11e8b2b4` |
| [`schemas/celaut.Limit.descriptor`](schemas/celaut.Limit.descriptor) | celaut.Limit | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1caa7fadd348b72366ce33b903efde749f87da9c486deb785f632c4301e88242` |
| [`schemas/celaut.Peer.descriptor`](schemas/celaut.Peer.descriptor) | celaut.Peer | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2cd9ba597d1bce91aee865d1445d95e5cb83fdb8b65c55625fba2b583fc02d3c` |
| [`schemas/celaut.Policy.descriptor`](schemas/celaut.Policy.descriptor) | celaut.Policy | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:97259e7532b0a2d5c7a7f3f5afe514d091ee9fc9981b82fcfc3a6fb89f3cf871` |
| [`schemas/celaut.Quantity.descriptor`](schemas/celaut.Quantity.descriptor) | celaut.Quantity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:01fff7d5c628a5d19e8c04be839584dedf84a9f6e4cfb01d8c8c8a02e8676ab3` |
| [`schemas/celaut.Rate.descriptor`](schemas/celaut.Rate.descriptor) | celaut.Rate | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:4b140828b8b4656f79681c097aa2122713193848b192b74539f396980a75ab83` |
| [`schemas/celaut.ReputationOpinion.descriptor`](schemas/celaut.ReputationOpinion.descriptor) | celaut.ReputationOpinion | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d1c8feca55f0914345cb50fdef347f903d2badc63a825d2b4c0a2327f76d5f4a` |
| [`schemas/celaut.ReputationProof.descriptor`](schemas/celaut.ReputationProof.descriptor) | celaut.ReputationProof | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:073d7563eb8a8722f33e19829bb243fcf18338c773c42f4ea6dd80f25b34d5ae` |
| [`schemas/celaut.Service.Api.Slot.descriptor`](schemas/celaut.Service.Api.Slot.descriptor) | celaut.Service.Api.Slot | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:2422d18dfa09055ac76773c8da96fe3f3ad03900c5329aa9c9bd795394cbbcfb` |
| [`schemas/celaut.Service.Api.descriptor`](schemas/celaut.Service.Api.descriptor) | celaut.Service.Api | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:16473ef11756ba3b9b1abcb42e6672030679606d0a40139607587e66aa8b58a8` |
| [`schemas/celaut.Service.Container.Init.descriptor`](schemas/celaut.Service.Container.Init.descriptor) | celaut.Service.Container.Init | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:434402b5c1177f41fc8bd186a46e71ac383a50afecf78762d4f7846ea600983d` |
| [`schemas/celaut.Service.Container.Resources.descriptor`](schemas/celaut.Service.Container.Resources.descriptor) | celaut.Service.Container.Resources | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:483f368b816c228d6db86cdb314204c45e4d376aa734bdcf5835b6a12d31c130` |
| [`schemas/celaut.Service.Container.descriptor`](schemas/celaut.Service.Container.descriptor) | celaut.Service.Container | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8241aec5783a5cc8914521efc07c076df823edc4f866b63041e32066b3bf5a30` |
| [`schemas/celaut.Service.Network.descriptor`](schemas/celaut.Service.Network.descriptor) | celaut.Service.Network | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c9a38134f1d8b47c3a072018930bfa4b0e9abfaf73b2d4f40f07309506afc661` |
| [`schemas/celaut.Service.descriptor`](schemas/celaut.Service.descriptor) | celaut.Service | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:84d9172ba42030ec8804849761c1290d6afc4088240665947caae96b11106f01` |
| [`schemas/celaut.Signed.descriptor`](schemas/celaut.Signed.descriptor) | celaut.Signed | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:fab478ccc0cd3790c4b568cd5fccd70668c7e1c2c6148b84b6bccd672480108c` |
| [`schemas/celaut.StartReceipt.descriptor`](schemas/celaut.StartReceipt.descriptor) | celaut.StartReceipt | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:3341e72943341c060a9045f15067125a14e7cba7a39130eff581d54cf8fefdc0` |
| [`schemas/celaut.TunnelCheckpoint.descriptor`](schemas/celaut.TunnelCheckpoint.descriptor) | celaut.TunnelCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:08140cad0cf25e43214517f6e7a60a488e1420fed95f9facec64f9b7f89c2e27` |
| [`schemas/celaut.Uri.descriptor`](schemas/celaut.Uri.descriptor) | celaut.Uri | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c8dd15cfffec0733934c2dc500c2b78577dffc6031b83406a731459a78b6eb39` |
| [`schemas/celaut.chat.ChatEntry.descriptor`](schemas/celaut.chat.ChatEntry.descriptor) | celaut.chat.ChatEntry | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a4b2fd797b766153d909cbcbb7d17ce6938a8f6cc3b2a418f0c4ee26d3147014` |
| [`schemas/celaut.observe.ObserveCheckpoint.descriptor`](schemas/celaut.observe.ObserveCheckpoint.descriptor) | celaut.observe.ObserveCheckpoint | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:b592c976ff7c67a036f6fae306504bfaabc2da4241b67c3448573b3ecf478be1` |
| [`signatures/schemes/ed25519.descriptor`](signatures/schemes/ed25519.descriptor) | ed25519 | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19af4fe7da5b4f062d81ae02d5417910526829ccfb81649d7ce1ecfd3f5cb445` |
| [`terms/conditions/closed-growth.descriptor`](terms/conditions/closed-growth.descriptor) | closed-growth | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:0feacf3679403ecff1044c41a0678f00aa0aa90fdb9997981d7a4641f11ea4c2` |
| [`terms/conditions/disk-over-at-most.descriptor`](terms/conditions/disk-over-at-most.descriptor) | disk-over-at-most | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d832b2965193961964747521416c2ca115b2e313ed10951d293aba26eb5697a9` |
| [`terms/conditions/hibernated-reclaim.descriptor`](terms/conditions/hibernated-reclaim.descriptor) | hibernated-reclaim | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:ec9104269748945acdd94e9cd3382b280fa253441fcceb57db3542f9f5989b71` |
| [`terms/conditions/on-close.descriptor`](terms/conditions/on-close.descriptor) | on-close, on_close | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:42edb4b52b6cf5da77a266f693151e734000ca18293a9d63897db5b0410591a7` |
| [`terms/conditions/scarcity-curve.descriptor`](terms/conditions/scarcity-curve.descriptor) | scarcity-curve, scarcity_curve | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9f26fe8a049d6c0f51a206077b3d6a0d4f74936a8e5e4c8edbc16f133ae34a2d` |
| [`terms/conditions/schedule.descriptor`](terms/conditions/schedule.descriptor) | schedule, activity window | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:a048e34efc90554ce57979560669adaff551e050b719526de31d3277574bf897` |
| [`terms/promises/device-wipe.descriptor`](terms/promises/device-wipe.descriptor) | device-wipe | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:5c6017c3f231c1491eb97dc7c274d1f4cb8631f9cf736ef0402d96e4028cadc6` |
| [`terms/promises/free-below-load.descriptor`](terms/promises/free-below-load.descriptor) | free-below-load, free_while_scarcity_below | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:03d68fb3bea1bb4c202c771fbea58d3b5ee00a8050b0e180743280d9cd96657a` |
| [`terms/promises/hibernated-grace.descriptor`](terms/promises/hibernated-grace.descriptor) | hibernated-grace, suspended_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:46b4df8d9e92e10c5681edd34ad3de8826c436fe70291d1ed74b14ee1a88f736` |
| [`terms/promises/launch-load.descriptor`](terms/promises/launch-load.descriptor) | launch-load, launch_scarcity | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:bb421de04f02dcbb7bb2d591f51c5f4f94c5a34b9079ec0b620863d759ca13c6` |
| [`terms/promises/new-client-credit.descriptor`](terms/promises/new-client-credit.descriptor) | new-client-credit, credit_mu_per_new_client | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:66566cd10eaf42593d624150dc8066a8680a80df37f49a456a237feae59f3aff` |
| [`terms/promises/price-bound.descriptor`](terms/promises/price-bound.descriptor) | price-bound, price_bounded, price_volatility | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:c1163e9091e1d648cde88dd66bea13ed8966f7069388d4215ffb33068412dfbb` |
| [`terms/promises/scarcity-max.descriptor`](terms/promises/scarcity-max.descriptor) | scarcity-max, scarcity_max_multiplier | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:74b5e9d8707ab608b29bf2e9aec9aaf299edfea71d5754bdc776a2b7c4778b61` |
| [`terms/promises/share-cost.descriptor`](terms/promises/share-cost.descriptor) | share-cost | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:19a6dac617647027a058ef04025d0b45566cffad842ce6a917dda73ce74e5bef` |
| [`terms/promises/share-lifetime.descriptor`](terms/promises/share-lifetime.descriptor) | share-lifetime | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:8df2a1b21bf644a94067ff5501f07959a1671e2164e0e881950d11c3c8511035` |
| [`terms/promises/statement-retention.descriptor`](terms/promises/statement-retention.descriptor) | statement-retention, retention_days | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:d1a7af500bfe2f66be41288283eaba9cde69356a0ec0192c41e6048eebea774c` |
| [`terms/promises/stop-notice.descriptor`](terms/promises/stop-notice.descriptor) | stop-notice, stop_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:9a34c1fd0b70774f19758384d529c3236e164142b00676cd4ff89dc9c1c12022` |
| [`terms/promises/wake-failure-grace.descriptor`](terms/promises/wake-failure-grace.descriptor) | wake-failure-grace, revive_failure_grace | `0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8:1c260f25adda573c082f0ae3e662e58bd74f6d74d965b23b97f76108d956811e` |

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
