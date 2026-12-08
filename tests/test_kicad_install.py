"""eda.kicad install / uninstall: the AgentEDA library wired into a KiCad config directory (a temporary copy here)."""

import json

from eda import kicad

SYM = '(sym_lib_table\n\t(version 7)\n\t(lib (name "KiCad") (type "Table") (uri "/k/sym-lib-table") (options "") (descr "d"))\n)\n'
FP = SYM.replace("sym_lib_table", "fp_lib_table")


def config(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "sym-lib-table").write_text(SYM)
    (cfg / "fp-lib-table").write_text(FP)
    (cfg / "kicad_common.json").write_text(json.dumps({"environment": {"vars": None}, "other": 1}))
    return cfg


def built(tmp_path):
    out = tmp_path / "out"
    (out / "AgentEDA.pretty").mkdir(parents=True)
    (out / "AgentEDA.kicad_sym").write_text("(kicad_symbol_lib)")
    return out


def test_install_is_idempotent_and_uninstall_restores(tmp_path):
    cfg, out = config(tmp_path), built(tmp_path)
    rc, lines = kicad.install(out, cfg)
    assert rc == 0 and lines[-1].startswith("PASS: AgentEDA installed in ")
    kicad.install(out, cfg)  # again: still one entry
    sym = (cfg / "sym-lib-table").read_text()
    assert sym.count('(name "AgentEDA")') == 1 and '(name "KiCad")' in sym
    assert '(uri "${AGENTEDA_KICAD}/AgentEDA.kicad_sym")' in sym
    assert '(uri "${AGENTEDA_KICAD}/AgentEDA.pretty")' in (cfg / "fp-lib-table").read_text()
    common = json.loads((cfg / "kicad_common.json").read_text())
    assert common["environment"]["vars"] == {"AGENTEDA_KICAD": str(out.resolve())} and common["other"] == 1
    assert len(list(cfg.glob("sym-lib-table.bak-*"))) >= 1
    rc, lines = kicad.install(config=cfg, remove=True)
    assert rc == 0 and lines[-1].startswith("PASS: AgentEDA removed from ")
    assert (cfg / "sym-lib-table").read_text() == SYM and (cfg / "fp-lib-table").read_text() == FP
    assert json.loads((cfg / "kicad_common.json").read_text())["environment"]["vars"] is None


def test_install_refuses_without_a_build_or_a_config(tmp_path):
    cfg = config(tmp_path)
    rc, lines = kicad.install(tmp_path / "nothing", cfg)
    assert rc == 1 and "holds no built library" in lines[0]
    assert (cfg / "sym-lib-table").read_text() == SYM and not list(cfg.glob("*.bak-*"))
    rc, lines = kicad.install(built(tmp_path), tmp_path / "no-such-dir")
    assert rc == 1 and "no KiCad 10 config directory" in lines[0]


def test_install_creates_missing_tables(tmp_path):
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    assert kicad.install(built(tmp_path), cfg)[0] == 0
    text = (cfg / "sym-lib-table").read_text()
    assert text.startswith("(sym_lib_table") and text.count('(name "AgentEDA")') == 1
    assert json.loads((cfg / "kicad_common.json").read_text())["environment"]["vars"]["AGENTEDA_KICAD"]
