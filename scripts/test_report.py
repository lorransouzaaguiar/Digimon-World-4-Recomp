#!/usr/bin/env python3
"""Testes do relatorio de problema e do "Relatar um problema" do launcher
(launcher/report.py e o Backend), fora da tela e numa pasta de dados temporaria:
nao abre janela, nao abre o navegador, nao toca nos logs de verdade.

    scripts/test_report.py              (~2 s)
    scripts/test_report.py <log>        mostra o relatorio que sairia desse log

Cobre: o diagnostico tirado do log inteiro (crash, travamento com o despejo de
todas as threads, linhas de erro, rastreio do CRI, serie de fps, como o processo
terminou), o nome da pasta pessoal fora do relatorio e do anexo, o .zip com os
ultimos logs inteiros, o endereco do issue (repositorio certo, dados da maquina,
log fora do texto) e o caso sem log nenhum.
"""
import os
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "launcher"))
import report  # noqa: E402

FAILS = []
HOME = str(Path.home())


def check(cond, what):
    print(("  ok    " if cond else "  FALHA ") + what)
    if not cond:
        FAILS.append(what)


def noise(n, start=0):
    return "".join("  [KERNEL] chamada %d\n  [READ] bloco %d\n" % (i, i) for i in range(start, start + n))


def fps(values):
    return "".join("[VK] %.1f fps | por frame: 10 draws -> 1 lotes\n[VK] jogo: 1.0 kicks/frame\n" % v for v in values)


BOOT = ("Config: launcher teste | renderer=vulkan\n[SDL2] audio initialized: driver pipewire\n"
        "[BOOT] D:\\ -> " + HOME + "/jogo\n[VK] placa 0: Placa de Teste\n"
        "[VK] apresentacao: direta pela GPU (swapchain)\n  [FILE] D:\\drivers.ini (disp 1) -> 0xC0000034 FAILED\n")
DUMP = "".join("\n[DUMP] thread %d  guest esp=00F7FF00 eax=00000000\n  retornos do guest: 00257FB0 0024D4C0\n"
               "%s" % (i, "".join("/lib/libc.so.6(+0x%x) [0x7f00]\n" % j for j in range(40))) for i in range(12))
STALL_LOG = (BOOT + fps([60, 60, 59.5]) + noise(3000)
             + "[CRI] espera de vblank: 250 ms desde a anterior (ret guest 0x00257FB0, flip 9000)\n"
             + "[VK] erro: VK_ERROR_DEVICE_LOST em vkQueueSubmit (quadro 9001)\n" * 3
             + "[AUDIO] fluxo ADX parou\n" + fps([31.5, 12]) + noise(3000, 3000)
             + "[STALL] nenhum flip ha 5.0 s (ultimo flip 9100); despejando todas as threads\n" + DUMP
             + "[STALL] fim do despejo\n" + noise(400, 6000)
             + "\n[LAUNCHER] game process ended: exit code 0 at 2026-01-01 00:10:00\n")
CRASH_LOG = (BOOT + fps([60]) + noise(500) + "[ICALL] Failed to resolve VA 0x00123450\n" * 2
             + "\n[CRASH] SIGSEGV em RIP=0x7f00, endereco=0x10 (VA guest 0x00000010)\n"
             "  guest: eax=00000000 ecx=00000000\n  backtrace do host:\n" + HOME + "/build/dw4_recomp(+0x10) [0x1]\n")


def unit():
    print("diagnostico (launcher/report.py)")
    with tempfile.TemporaryDirectory(prefix="dw4-report-") as tmp:
        tmp = Path(tmp)
        log = tmp / "run-20260101-000000.log"
        log.write_text(STALL_LOG)
        out = report.analyze(report.read_lines(log))
        text = "\n".join(out)
        check(out[0] == "verdict: STALL (never resumed)", "travamento sem retomada vira o veredito")
        check(all("[DUMP] thread %d " % i in text for i in range(12)) and "[STALL] fim do despejo" in text,
              "o despejo das 12 threads entra inteiro (ele nao cabe nas 300 linhas do fim)")
        check("[AUDIO] fluxo ADX parou" in text.split("[STALL] nenhum flip")[0].split("FREEZE 1 of 1")[1],
              "as linhas uteis de antes do travamento entram, sem o ruido do meio")
        check("x3 " in text and "VK_ERROR_DEVICE_LOST" in text, "linhas de erro distintas, com contagem")
        check("drivers.ini" not in text.split("error-like lines")[1].split("start of the log")[0],
              "falhas que todo log tem ficam fora da lista de erros")
        check("[CRI] trace (DW4_CRI_TRACE=1): 1 lines" in text, "rastreio do CRI")
        check("  60x3 32 12" in text and "lowest: sample 5" in text, "serie de fps em ordem e a pior amostra")
        check("process: game process ended: exit code 0" in text, "como o processo terminou")
        check("[SDL2] audio initialized" in text and "[KERNEL] chamada 5\n" not in text.split("end of the log")[0],
              "comeco do log sem ruido")
        check(report.status(log) == "STALL" and "min" in report.duration(log), "lista de sessoes: STALL e duracao")
        log.write_text(STALL_LOG + "[STALL] retomou apos 9.0 s sem flip (flip 9101)\n")
        check(report.analyze(report.read_lines(log))[0] == "verdict: no crash or freeze recorded"
              and report.status(log) == "ok (stall resumed)", "travamento que retomou nao e veredito")
        log.write_text(CRASH_LOG)
        text = "\n".join(report.analyze(report.read_lines(log)))
        check(text.startswith("verdict: CRASH") and "backtrace do host" in text and report.status(log) == "CRASH",
              "crash: veredito e bloco inteiro")
        check("unresolved ICALL: 2 hits, 1 targets: 0x00123450x2" in text, "contagem de ICALL sem resolucao")
        log.write_text("")
        check(report.analyze(report.read_lines(log))[0].startswith("verdict: no crash"), "log vazio nao quebra")


def backend():
    print("launcher (Backend)")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    with tempfile.TemporaryDirectory(prefix="dw4-report-") as tmp:
        data = Path(tmp) / "data"
        os.environ["DW4_DATA_DIR"] = str(data)
        os.environ["DW4_CRI_TRACE"] = "1"
        import dw4_launcher as L
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance() or QGuiApplication([])
        opened, msgs = [], []
        L.QDesktopServices.openUrl = staticmethod(lambda url: opened.append(url.toString(L.QUrl.FullyEncoded)) or True)
        b = L.Backend()
        b.message.connect(msgs.append)
        logs = data / "logs"

        z = b.write_bug_zip(b._report()[1], [])
        head = b._report()[0]
        check(not b._report()[2] and zipfile.ZipFile(z).namelist() == ["report.txt"]
              and "issues/new" in b.issue_url(head, z.name), "relato funciona sem log nenhum")
        b.makeReport()
        check(msgs and msgs[-1] == L.STR[b._lang()]["no_log"], "relatorio sem log: avisa em vez de gravar")

        logs.mkdir(parents=True, exist_ok=True)
        (logs / "run-20260101-000000.log").write_text(CRASH_LOG)
        (logs / "run-20260101-000100.log").write_text(BOOT + fps([60]))
        (logs / "run-20260101-000200.log").write_text(STALL_LOG)
        (logs / "run-20260101-000300.log").write_text(BOOT + fps([60, 57.5]) + HOME + "/x\n")
        (logs / "run-20260101-000400.log").write_text(STALL_LOG)
        b.makeReport()
        rep = sorted(logs.glob("report-*.txt"))
        text = rep[-1].read_text() if rep else ""
        check("verdict: STALL" in text and "[DUMP] thread 11 " in text, "relatorio: diagnostico do ultimo log")
        check(all(k in text for k in ("version: ", "install: ", "system: ", "memory: ", "gpu: ", "screens: ",
                                      "options: ", "game exe: ", "saves: ", "vulkan loader: ")),
              "relatorio: versao, instalacao, sistema, memoria, placa, monitores, opcoes, executavel, saves")
        check("DW4_CRI_TRACE=1" in text, "relatorio: variaveis de ambiente que mudam o jogo")
        check("fps (5 s samples): min 12.0" in text, "relatorio: faixa de fps")
        inv = [ln for ln in text.splitlines() if ln.startswith("  run-")]
        check(len(inv) == 5 and "CRASH" in inv[-1] and "STALL" in inv[0] and inv[1].rstrip().endswith("ok"),
              "relatorio: lista das sessoes guardadas e como cada uma terminou")
        check(HOME not in text, "relatorio: sem o nome da pasta pessoal")

        b.reportBug()
        zips = sorted(logs.glob("relato-*.zip"))
        with zipfile.ZipFile(zips[-1]) as zf:
            names = zf.namelist()
            whole = zf.read("run-20260101-000400.log").decode()
            everything = "".join(zf.read(n).decode() for n in names)
        check(names == ["report.txt", "run-20260101-000400.log", "run-20260101-000300.log", "run-20260101-000200.log"],
              "relato: .zip com o relatorio e os 3 ultimos logs")
        check("[KERNEL] chamada 0\n" in whole and "[KERNEL] chamada 6399\n" in whole, "relato: o log vai inteiro")
        check(HOME not in everything, "relato: anexo sem o nome da pasta pessoal")
        url = opened[-1] if opened else ""
        body = unquote(url)
        check(url.startswith("https://github.com/lorransouzaaguiar/Digimon-World-4-Recomp/issues/new?title="),
              "relato: abre um issue novo no repositorio do projeto")
        check(all(k in body for k in ("system: ", "gpu: ", "options: ", "memory: ", zips[-1].name)),
              "relato: leva sistema, placa, opcoes e o nome do arquivo a arrastar")
        check("[DUMP]" not in body and "[KERNEL]" not in body and len(url) < 6000 and HOME not in body,
              "relato: o log nao vai no texto, so no anexo (%d caracteres)" % len(url))
        check(msgs[-1].startswith(L.STR[b._lang()]["bug_done"]) and zips[-1].name in msgs[-1], "relato: aviso com o arquivo")

        for i in range(15):
            (logs / ("relato-20250101-0000%02d.zip" % i)).write_text("x")
            (logs / ("report-20250101-0000%02d.txt" % i)).write_text("x")
        b.makeReport()
        b.write_bug_zip("x", [])
        # (no mesmo segundo o nome se repete, por isso KEEP_LOGS - 1 tambem vale)
        check(all(L.KEEP_LOGS - 1 <= len(list(logs.glob(g))) <= L.KEEP_LOGS for g in ("relato-*.zip", "report-*.txt")),
              "relatorios e anexos antigos nao se acumulam")

        L.log_exit(logs / "run-20260101-000300.log", 139, " (killed by a signal or failed to start)")
        check("exit code 139 (killed" in "\n".join(report.analyze(report.read_lines(logs / "run-20260101-000300.log"))),
              "o launcher anota no log como o jogo terminou")
        del app


def main():
    if len(sys.argv) > 1:
        print("\n".join(report.analyze(report.read_lines(Path(sys.argv[1])))).replace(HOME, "~"))
        return 0
    unit()
    backend()
    print("\n%s" % ("TUDO OK" if not FAILS else "%d FALHA(S): %s" % (len(FAILS), "; ".join(FAILS))))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
