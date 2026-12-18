from tests.conftest import RIJEKA, SAMPLE, write_raw
from tracker.__main__ import main


def write_config(tmp_path, language=None):
    cfg = tmp_path / "config.toml"
    lang_line = f'language = "{language}"\n' if language else ""
    cfg.write_text(lang_line + 'data_dir = "data"\ndb_path = "data/t.db"\n'
                   '[konzum]\ncity = "RIJEKA"\ndays = 14\nworkers = 1\n')
    write_raw(tmp_path / "data", RIJEKA)
    return cfg


def run(cfg, *args):
    main(["--config", str(cfg), "import"])
    main(["--config", str(cfg), *args])


def test_search_croatian_by_default(tmp_path, capsys):
    run(write_config(tmp_path), "search", "nes", "black")
    out = capsys.readouterr().out
    assert "NAPITAK NES XPRESS BLACK 250ml" in out
    assert "1,79 €" in out
    assert "Naziv" in out


def test_search_english_with_flag(tmp_path, capsys):
    run(write_config(tmp_path), "--lang", "en", "search", "nes", "black")
    out = capsys.readouterr().out
    assert "€1.79" in out
    assert "Name" in out


def test_language_from_config(tmp_path, capsys):
    run(write_config(tmp_path, language="en"), "search", "xyzxyz")
    assert "No results." in capsys.readouterr().out


def test_no_results_croatian(tmp_path, capsys):
    run(write_config(tmp_path), "search", "xyzxyz")
    assert "Nema rezultata." in capsys.readouterr().out


def test_help_in_english(tmp_path, capsys):
    import pytest
    with pytest.raises(SystemExit):
        main(["--config", str(write_config(tmp_path)), "--lang", "en", "--help"])
    assert "Price tracking for retail chains" in capsys.readouterr().out


def test_promos_command(tmp_path, capsys):
    cfg = write_config(tmp_path)
    xpress = "NAPITAK NES XPRESS BLACK 250ml,90391134,NESCAFE,0.25 l,ko,1.79,NE,"
    day1 = SAMPLE.read_text(encoding="utf-8").replace(xpress, xpress.replace("1.79,NE", "1.49,NE"))
    write_raw(tmp_path / "data", RIJEKA.replace("20261126", "20261125"), day1, day="2026-11-25")
    day2 = SAMPLE.read_text(encoding="utf-8").replace(xpress, xpress.replace("1.79,NE,", "1.49,DA,Akcija"))
    write_raw(tmp_path / "data", RIJEKA, day2)
    main(["--config", str(cfg), "import"])
    main(["--config", str(cfg), "--lang", "en", "promos"])
    out = capsys.readouterr().out
    assert "Promotions on 2026-11-26" in out
    assert "NAPITAK NES XPRESS BLACK 250ml" in out
    assert "not below 30-day low" in out


def test_promos_filter_by_reason(tmp_path, capsys):
    cfg = write_config(tmp_path)
    xpress = "NAPITAK NES XPRESS BLACK 250ml,90391134,NESCAFE,0.25 l,ko,1.79,NE,"
    day1 = SAMPLE.read_text(encoding="utf-8").replace(xpress, xpress.replace("1.79,NE", "1.49,NE"))
    write_raw(tmp_path / "data", RIJEKA.replace("20261126", "20261125"), day1, day="2026-11-25")
    main(["--config", str(cfg), "import"])
    capsys.readouterr()
    main(["--config", str(cfg), "--lang", "en", "promos", "--reason", "raised_before"])
    out = capsys.readouterr().out
    assert "No results." in out

