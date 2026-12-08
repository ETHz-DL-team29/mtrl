import zipfile

import pytest

pytest.importorskip("yaml")

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from prepare_parice import SPLITS, STRICT, read_parice  # noqa: E402


def test_read_parice(tmp_path):
    z = tmp_path / "p.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("ParIce-train.21.10/tsv/eso.tsv", "Hello there friends.\tHalló vinir.\nno tab line\n a\tb\tc \n")
        f.writestr("ParIce-train.21.10/tsv/norden.tsv", "One two three four.\tEinn tveir þrír fjórir.\n")
    out = read_parice(z, ["eso", "norden"])
    assert out == {"ParIce-eso": [("Hello there friends.", "Halló vinir."), ("a", "b\tc")],
                   "ParIce-norden": [("One two three four.", "Einn tveir þrír fjórir.")]}


def test_splits():
    assert SPLITS["parice_strict"] == (False, STRICT, 20_000)
    assert "opensubtitles" in SPLITS["parice_huaq"][1] and "opensubtitles" not in STRICT
    assert SPLITS["wmt_parice"][0] and SPLITS["wmt_parice"][2] == 200_000
    assert not {"bible", "kde4", "ubuntu"} & set(STRICT)
