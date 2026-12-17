"""The PyPI wheels from the pinned sherpa-onnx and sherpa-onnx-core releases."""

from dataclasses import dataclass
from functools import lru_cache

_VERSION = "1.13.8"
_PYPI = "https://files.pythonhosted.org/packages"


@dataclass(frozen=True)
class Wheel:
    filename: str
    url: str
    size: int
    sha256: str


@lru_cache(maxsize=1)
def speech_wheels() -> tuple[Wheel, ...]:
    """Pick wheels compatible with the running Python ABI and operating system."""
    # Source installs with sherpa-onnx already present do not need wheel selection.
    from packaging.tags import Tag, parse_tag, sys_tags

    supported_tags = list(sys_tags())
    selected = []
    for package, files in _FILES.items():
        by_tag: dict[Tag, Wheel] = {}
        for tags, size, path, sha256 in files:
            filename = f"{package}-{_VERSION}-{tags}.whl"
            wheel = Wheel(filename, f"{_PYPI}/{path}/{filename}", size, sha256)
            by_tag.update(dict.fromkeys(parse_tag(tags), wheel))
        compatible = next((by_tag[tag] for tag in supported_tags if tag in by_tag), None)
        if compatible is None:
            return ()
        selected.append(compatible)
    return tuple(selected)


# Published file paths, sizes rounded to 0.1 MB, and SHA-256 digests from PyPI.
# https://pypi.org/project/sherpa-onnx/1.13.8/#files
# https://pypi.org/project/sherpa-onnx-core/1.13.8/#files
_FILES = {
    "sherpa_onnx": (
        ("cp314-cp314-win_arm64", 2_300_000,
         "1f/38/ce056f2cdcfa9abcf40ea572cc8ece2fac4fe19a5fe2f1ec589cf71e412c", "ecce26fe96e4b733356568fac1e99df7038e9871b94b70d9f731e2ea8656db67"),
        ("cp314-cp314-win_amd64", 2_400_000,
         "24/a5/100a7c200e696b2756838b0bdb83e9cf96f62e524d44d43daba0a8e9d6fe", "1ced230bdd02f4d50106ce5c41e5f9142b45248e67ca532c84439d0475932bb8"),
        ("cp314-cp314-win32", 2_000_000,
         "b3/34/48d01cc8581f3d4354eb14f1c91a04b52c4c2024ae7c3ce465355aa6d227", "bf5f95bfd992f5dd3f897f57fc13f9d0174e16e48c19d43a24923cc5fb61ded1"),
        ("cp314-cp314-manylinux2014_x86_64.manylinux_2_17_x86_64", 4_400_000,
         "2d/e2/b1af63c1f6a9e0025cbc9aa3b1814ba97ede63db0ad9f297bb9f268fdfc2", "97309e4b5d9850490085da61e35b0fca002a39ec9da93cd9e21d2d0dcc1cc62a"),
        ("cp314-cp314-manylinux2014_aarch64.manylinux_2_17_aarch64", 4_200_000,
         "4f/9a/51821829b5735b3d7ce607992a62fe93d5f7215cda324c11191c77d49b9b", "45f16c9fabc3d7ce31ba9722ff8196627ddcaa5ffd02413ad0664ad1952ba419"),
        ("cp314-cp314-macosx_11_0_arm64", 2_100_000,
         "33/f5/ff7f45799a1a77f165410fce5080be2cb59cfc98375bf4a56d7d1fe80540", "7fa6ec595a8b4bba2b91e6f8e58647777050ac4eb9845f5a5026c20636c0e2be"),
        ("cp314-cp314-macosx_10_15_x86_64", 2_400_000,
         "f5/fb/e8a289419f38ed9eb1882d22c12a2680254e5eb945e8e2517c5b2281dd23", "22f699e1fb2e8dafe02b1521ce74e0928b38cb68ad19f481380acf51e6a6965b"),
        ("cp314-cp314-macosx_10_15_universal2", 4_500_000,
         "91/2c/4aee534542f2de43c3dadfbe7d436fdecfb28e4c6d5a12f75febdc3f5f8e", "c8121c87eb80c86a8dbe2cf54ed11ca1150ae0001223bac902471e7b4608e1a9"),
        ("cp314-cp314-linux_armv7l", 12_200_000,
         "76/b9/832bab8dc5116bb29b0ff7cc1aed5122ab2115c6bb947140073f6930fe67", "40a7a26e4af197f6b46e73e73cc6792c3401b12377e7d8d674766a5cb67ce4ac"),
        ("cp313-cp313-win_arm64", 2_200_000,
         "71/96/86a9571b95336e9968519acedcb33f17fb4c3512e961344f6daed47636cc", "15e2d2ac2524e42efb40057f6e1d7cc53529417e791f5cf1bdd721a0ec2b1f7e"),
        ("cp313-cp313-win_amd64", 2_300_000,
         "52/1f/a96759b33dab99647e57f94040d678c332e0d7eb595127d1e0b4e0b9af27", "195455d8d6cc49f616e9d459b7d08f10a32daf2ddcbe90d4d479a8ba9aab28bf"),
        ("cp313-cp313-win32", 2_000_000,
         "04/3d/a5f41332fe672e139f542541cb1afecf96addcbb72ee4bf84b0f9ba3dd22", "4bbc4dbbd539fd83c28aa7a076e0e5e1c5c4c4cc9e31fc5bd956b4e8b032fcfc"),
        ("cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64", 4_400_000,
         "8f/eb/b77acde02d9eee359436ade9239d9ade4351b09fbe85387a293f341c19ed", "0e5d870fb0648befb94e260c11de4cf4b293b2a90a63e3a6a2869be698927bc4"),
        ("cp313-cp313-manylinux2014_aarch64.manylinux_2_17_aarch64", 4_200_000,
         "13/e3/115476caa9f80cd5f55e4e7b777a6c2d01a133d10f8fae574ba869fc48c3", "916ec38242e779ee3a99f7b161bd1bf3b02a7fad34cb073d091021c0469e0b58"),
        ("cp313-cp313-macosx_11_0_arm64", 2_100_000,
         "ce/7b/9829c8e222e6103fd3571523252974c1095c49ae7d1511babf46c4f0d6ea", "2c5a1799c326715b1ee69dae3be48883ddc6fb922fb813067606f7e9a29ea234"),
        ("cp313-cp313-macosx_10_15_x86_64", 2_400_000,
         "7d/4d/b442afd30eff64b83112b54fa866c5d2e3a5aeec13ee8bd665c7b146fba1", "5f8df54514af5025b9d428403dd9a27f6fe252b5e162311bf5c47228a50d0cc5"),
        ("cp313-cp313-macosx_10_15_universal2", 4_500_000,
         "cf/7c/21316b8e438598da6f54cc5eea6994fbb9d508caf4afd8292b76802b244c", "d2f50ad1b1e1918c0358270846288bdc1636b130bea4d9d85088a14bb7de69b1"),
        ("cp313-cp313-linux_armv7l", 12_200_000,
         "c8/c5/172fddb0ab34bed7f645df376d4c2e19deb5b3bc336ca06e1f7a52777e48", "bbd93a09fa01fb32c222614a7f939495d8966fc15e1cb3943d7a79d3fe7291bd"),
        ("cp312-cp312-win_arm64", 2_200_000,
         "ea/0e/237f9baaa3da5c029a06803a7587d4717ec191284d6f3972c679683ad6d8", "1613f14db38b6936098c660f610baee95541378edbdec39a973a591d8df58f5b"),
        ("cp312-cp312-win_amd64", 2_300_000,
         "24/af/33e9dcaa527bbc0c2526959713626607a46da2d7b19871b7773d8607d356", "566e49ad3fb2aa8ceb723a52f9809aa6c2ee0a5eb3b0946c3fd2374af807a5c6"),
        ("cp312-cp312-win32", 2_000_000,
         "39/62/a6cc995ea40fd88a14b5d312d7b86b49ab65213e501f15fabe00cf79e1e5", "90e0c7b16fe6be32361dc3f6d2a66e8f74e8085079e91da1bee1acea772b769d"),
        ("cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64", 4_400_000,
         "13/78/2f712b7408ddbb64614c20388912414705b728516224e737b63f2adec94a", "6949773017647febc0c3696dffb2c67dd3febd4737b87e3dd135a42773704a06"),
        ("cp312-cp312-manylinux2014_aarch64.manylinux_2_17_aarch64", 4_200_000,
         "1f/5f/22e1571146b2c0b581657562d5919b69da13ed93dc70049f42d45fe9e84c", "2520b1e7b779a29a493a8cec893612218dfad7304786bf3f64df2ff7ac6c3302"),
        ("cp312-cp312-macosx_11_0_arm64", 2_100_000,
         "78/6e/8d9b92e95896ec500084e706529f5637eff797246e74c498922f6aa13a53", "04b9268c348e9f4bd61315754ad06b02a3c185d3d7770acd8e2dcee9c2e039f9"),
        ("cp312-cp312-macosx_10_15_x86_64", 2_400_000,
         "36/e6/a19257d7c60bf04c07f8d0772b943b6596b6b10cfb0694b7794d36630d40", "ef218d6545a9dcc2aff7043f39026c7d78d6cf46a3876d450d508feebffc00a9"),
        ("cp312-cp312-macosx_10_15_universal2", 4_500_000,
         "a0/35/ed6cc5d2e29f29c9778975bec44ac5e8069e1a3528f7ff1306cbdcdab585", "17ff957b1b33849671262ddbac51815a5a82286f963091bddf85540c9e728c12"),
        ("cp312-cp312-linux_armv7l", 12_200_000,
         "e0/74/f88231aa67e7713b2509da3aa53756b9c85f42fc7a3abe3a4b825e2974bc", "6e50efbe69ff07f8b62d2d01f9d7f6e5854033be4b8d940fe9b575e873b22584"),
        ("cp311-cp311-win_arm64", 2_200_000,
         "86/e6/e86545b64d55e134f9eb15641d69943bc34b68d9db187043c6e95d002123", "41c3433fc044936808a9799b89a5e4c4f7b79d68eda8600d900a3f3724074099"),
        ("cp311-cp311-win_amd64", 2_300_000,
         "a8/95/9325a66149d5a54c53161eba9ba77f8ea7068dc8f921c3d8b75174261211", "171e6fac715bae20e11829e8dbfc70ed990ede1b35e6332f8121b27691a002de"),
        ("cp311-cp311-win32", 2_000_000,
         "2a/d2/b7601292ccc18f35cdb39a82f1bbb11e4ffe210bd235179c9da3715761f1", "de271d3338358dfb7cea1f780e7d99738437c0d9969f11b5bcf5d6660c6734b7"),
        ("cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64", 4_400_000,
         "ae/c6/1fe91047af08b30806f18fac55639037d3cf0247aeec97b7b7884407d6bf", "94fd1476b56ed36b851da8db9bd5144e92f669007ad54e0d8094913e4fbf1418"),
        ("cp311-cp311-manylinux2014_aarch64.manylinux_2_17_aarch64", 4_200_000,
         "c6/02/f2300e5cb07a611afcac5699a97c8d6f229f53a7c751882818ed40a7f72f", "b56808d19a79368dcaa507d02a4c1ce537ca713fab9fedd91256b4ec599c6bf7"),
        ("cp311-cp311-macosx_11_0_arm64", 2_100_000,
         "a9/74/dafb3c1c1ff82fc00abd098ade44811e48f3af88b4e3c2f1628567d0e80b", "8bb2b86ce44b5c5bb9949977177ddc36954c51097f81284d5ac48588e821ec07"),
        ("cp311-cp311-macosx_10_15_x86_64", 2_300_000,
         "d6/be/c2b2a42ffcb22224fa95c62280cdc1f955f30f21805a2fda7fd182539628", "a00d9ceeb4d9531d2f5bd90d194d53408461c5aa6ff46e65f8776ed37007f3d0"),
        ("cp311-cp311-macosx_10_15_universal2", 4_400_000,
         "3a/53/1248cf11cbba23e2b9b9e0cfed8945b73956398d331e89b61c8e2297c4ec", "b4c2e9c5fd12fe3ac6a21d76b45f16442d3b1d80691d81fbb0f8acfef250f5a3"),
        ("cp311-cp311-linux_armv7l", 12_200_000,
         "10/43/ac0418d7336b38df63a098bbb4d2c78d8d6ea981454de535ee94b1da2816", "5a324650a38f2d1dfac12305d5ee5f83265c805513e2e2b6dae7c52e3bf9eee6"),
    ),
    "sherpa_onnx_core": (
        ("py3-none-win_arm64", 16_100_000,
         "e4/e0/236bde7b6b9909d2f7f4282b9e18f5fa8d64b841e63265b508a86c3687a8", "85e9b12e9e985d73ad9165a1122c396e2c9384256a4023cd7cf9c91bc8d32073"),
        ("py3-none-win_amd64", 16_900_000,
         "94/38/64356ad97f68fffcf01fe7545407ad18a2ea86c1ffae5b0950f7fac73638", "5579e80196d516e6dae23c8f629292ce3142ab8869925d32b94612fd86f93733"),
        ("py3-none-win32", 14_800_000,
         "de/7d/e5a1de0269ed3d646f430beb1156f17b39899a1cae612dcf6e29a2867248", "44f7daed251d96da4a26486fcc42142cf863d8ba760c6bfececd0f210de40414"),
        ("py3-none-manylinux_2_35_armv7l", 10_100_000,
         "1c/e1/98b4cc1ebcb1345af440bdef50c23ae4a34c1308167c7a793d5098c13e6d", "2d875f5de5856e30f54917222463ddac9fcdfd4191c188b6f0e7f7c04482afa4"),
        ("py3-none-manylinux2014_x86_64", 10_600_000,
         "b6/ca/e27c1fb5c54b181d4a5450f3d5c789d9da02eb42dc9b20cfdab5dda4c864", "4da90acf435373d7b2ba9cc0be806e7e274d28f63f5780880b5dea6721626e36"),
        ("py3-none-manylinux2014_aarch64", 13_400_000,
         "9c/72/02227b14cd3fb3d504a8814ad144ed321a53331948c893821e02f4abb1d7", "a51a03d55c376c32e15dd63ea852236042ba91a5cd73e253bbf7cf21f6582ba9"),
        ("py3-none-macosx_11_0_arm64", 9_600_000,
         "8c/2a/2a47b423fe009bbbcb6d7eed7bcba755d6f9ae923b5664c7208128c32d06", "9312bbd46c93e31cecd3abda9cc8e71881d86cc3da3c35c7445ab04025b9fc3e"),
        ("py3-none-macosx_10_15_x86_64", 10_900_000,
         "17/2d/98e309811cff9fec48ae48a051b4caab44046755f6bc58daab0c475f40cb", "917422880287baa0f0ae1bd10d9528fa78af8cc7c233d2a953a185a4fe8d83f2"),
        ("py3-none-macosx_10_15_universal2", 20_400_000,
         "86/9d/3df22f9c151f4158c99cb38c2bf75cb864c9306316f16870b58ab0252dc7", "b279ad024b37f2999834abc5583fe9e70df0fb3f37c20a2d1e76e75ad2ccb1a1"),
    ),
}
