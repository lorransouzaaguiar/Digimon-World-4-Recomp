"""Relatorio de problema do launcher: o que se tira de um log do jogo e o anexo
(.zip) de um relato. Sem Qt, para rodar em teste (scripts/test_report.py).

O log do jogo e enorme (dezenas de milhares de linhas, quase tudo ruido do
toolkit) e o que explica um defeito raramente esta no fim: um travamento grava
o despejo de todas as threads ([STALL] ... [DUMP] ...), a musica que para deixa
rastro minutos antes de a tela travar. Por isso o relatorio le o log INTEIRO e
separa:

  - veredito (CRASH / STALL / OK) e como o processo terminou;
  - cada bloco [CRASH] e [STALL] inteiro, com as linhas que vieram antes;
  - linhas de erro distintas, com contagem e a linha onde apareceram primeiro;
  - rastreios opcionais ([CRI], DW4_CRI_TRACE=1) e contagens (ICALL, UNIMPL...);
  - a serie de quadros por segundo (uma amostra a cada 5 s);
  - o comeco do log (placa, renderizador, audio, controle) e o fim.

Nada do jogo entra: so texto do log. Quem chama tira o nome da pasta pessoal.
"""
import collections
import re
import zipfile
from datetime import datetime
from pathlib import Path

HEAD_LINES = 90             # linhas uteis do comeco do log
TAIL_LINES = 300            # fim do log, como sempre foi
BLOCK_LINES = 700           # teto de um bloco [CRASH] / [STALL]
BLOCKS_KEPT = 3             # o primeiro e os ultimos travamentos
CONTEXT_LINES = 40          # linhas uteis antes de um bloco
ERROR_KINDS = 60            # linhas de erro distintas
READ_MAX = 64 * 1024 * 1024  # de um log maior que isso, so o fim
ZIP_LOGS = 3                # logs inteiros no anexo (o ultimo e os anteriores)
ZIP_LOG_MAX = 20 * 1024 * 1024

# Ruido: o que o toolkit escreve a cada chamada do jogo e nao ajuda a ler.
NOISE = re.compile(r"^\s*\[(KERNEL|HEAP|CS|CONTIG|READ|GPU|PB|NV2A|APU|PATH|TEXUSE|OHCI\d?|BRIDGE|XBE|UNIMPL)\]"
                   r"|^\s+GS |token=|^\s*$|^\s+\[\s*\d+\] ")
PERF = re.compile(r"\] [\d.]+ fps \| por frame|\] jogo: [\d.]+ kicks/frame")
ERRORS = re.compile(r"error|\berro\b|falh|fail|fatal|abort|assert|\blost\b|perdid|warn|aviso|"
                    r"nao foi possivel|corromp|corrupt|invalid|invalido|denied|recus|VK_|GL_INVALID|GL_OUT|"
                    r"AddressSanitizer|malloc\(\)|free\(\)|Failed to resolve|nao e codigo|undecodable", re.I)
# Linhas com "failed" que todo log tem e nao sao defeito.
BENIGN = re.compile(r"contentmeta\.xbx|drivers\.ini|depth-failed")
TAG = re.compile(r"^\s*\[([A-Za-z0-9_]+)\]")
NUMS = re.compile(r"0x[0-9A-Fa-f]+|\b[0-9A-Fa-f]{8}\b|\d+(?:\.\d+)?")


def read_lines(log: Path) -> list:
    """As linhas do log (o fim, se ele passar de READ_MAX)."""
    try:
        with open(log, "rb") as f:
            size = log.stat().st_size
            f.seek(max(0, size - READ_MAX))
            return f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def status(log: Path) -> str:
    """Leitura rapida de um log, para a lista de sessoes: CRASH, STALL ou ok."""
    try:
        data = log.read_bytes()
    except OSError:
        return "?"
    if b"[CRASH]" in data:
        return "CRASH"
    stall = data.rfind(b"[STALL] nenhum flip")
    if stall >= 0:
        return "STALL" if data.find(b"[STALL] retomou", stall) < 0 else "ok (stall resumed)"
    return "ok"


def duration(log: Path) -> str:
    """Quanto durou a sessao: do horario no nome do log ate a ultima escrita."""
    m = re.search(r"run-(\d{8}-\d{6})", log.name)
    try:
        secs = int(log.stat().st_mtime - datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").timestamp())
    except (AttributeError, ValueError, OSError):
        return "?"
    return "%d min %02d s" % divmod(max(0, secs), 60)


def inventory(logs: list) -> list:
    """Uma linha por sessao guardada, da mais nova para a mais velha."""
    out = []
    for p in reversed(logs):
        try:
            kb = p.stat().st_size // 1024
        except OSError:
            continue
        out.append("  %s  %7d KB  %12s  %s" % (p.name, kb, duration(p), status(p)))
    return out


def _context(lines, at):
    """As ultimas linhas uteis antes da linha `at`."""
    out = []
    i = at - 1
    while i >= 0 and len(out) < CONTEXT_LINES:
        if not NOISE.search(lines[i]) and not PERF.search(lines[i]):
            out.append("%7d: %s" % (i + 1, lines[i]))
        i -= 1
    return out[::-1]


def _block(lines, start, end):
    body = lines[start:end]
    cut = len(body) - BLOCK_LINES
    if cut > 0:
        body = body[:BLOCK_LINES] + ["  ... (%d more lines of this block are in the full log)" % cut]
    return body


def _runs(values, per_line=16):
    """Valores em ordem, com as repeticoes juntas: 60 60 60 59 -> "60x3 59"."""
    runs = []
    for v in values:
        if runs and runs[-1][0] == v:
            runs[-1][1] += 1
        else:
            runs.append([v, 1])
    words = [v if k == 1 else "%sx%d" % (v, k) for v, k in runs]
    return ["  " + " ".join(words[i:i + per_line]) for i in range(0, len(words), per_line)]


def analyze(lines: list) -> list:
    """O diagnostico de um log, como linhas de texto."""
    n = len(lines)
    out = []
    crashes = [i for i, l in enumerate(lines) if l.startswith("[CRASH]")]
    stalls = [i for i, l in enumerate(lines) if l.startswith("[STALL] nenhum flip")]
    resumes = [i for i, l in enumerate(lines) if l.startswith("[STALL] retomou")]
    open_stall = bool(stalls) and (not resumes or resumes[-1] < stalls[-1])
    verdict = "CRASH" if crashes else "STALL (never resumed)" if open_stall else "no crash or freeze recorded"
    out.append("verdict: " + verdict)
    out.append("log lines: %d" % n)
    for l in lines:
        if l.startswith("[LAUNCHER]"):
            out.append("process: " + l[len("[LAUNCHER]"):].strip())
    if stalls:
        out.append("freezes (5 s without a frame): %d, resumed: %d" % (len(stalls), len(resumes)))

    # ── contagens ────────────────────────────────────────────────────────────
    text = "\n".join(lines)
    icall = collections.Counter(re.findall(r"Failed to resolve VA (0x[0-9A-Fa-f]+)", text))
    notcode = collections.Counter(re.findall(r"alvo (0x[0-9A-Fa-f]+) nao e codigo", text))
    unimpl = collections.Counter(re.findall(r"\[UNIMPL\].*?`([^`]+)` em (0x[0-9A-Fa-f]+)", text))
    stubs = collections.Counter(re.findall(r"\[STUB\] unresolved (0x[0-9A-Fa-f]+)", text))
    missing = sorted(set(re.findall(r"\[FILE\] missing (\S+)", text)) - {"D:\\drivers.ini"})
    if icall:
        out.append("unresolved ICALL: %d hits, %d targets: %s" % (
            sum(icall.values()), len(icall), " ".join("%sx%d" % kv for kv in icall.most_common(16))))
    if notcode:
        out.append("ICALL to non-code: %d targets: %s" % (len(notcode), " ".join(list(notcode)[:16])))
    if unimpl:
        out.append("untranslated instructions reached: " + " ".join("%s@%s" % k for k, _ in unimpl.most_common(16)))
    if stubs:
        out.append("unresolved stubs reached: " + " ".join(list(stubs)[:16]))
    if missing:
        out.append("missing files: " + " ".join(missing[:16]))
    tags = collections.Counter(m.group(1) for l in lines for m in [TAG.match(l)] if m and not m.group(1).isdigit())
    out.append("lines per tag: " + " ".join("%s=%d" % kv for kv in tags.most_common(30)))

    # ── quadros por segundo ao longo da sessao ───────────────────────────────
    fps = []
    for i, l in enumerate(lines):
        m = re.match(r"\[\w+\] ([\d.]+) fps \| por frame", l)
        if m:
            fps.append((i, m.group(1)))
    if fps:
        out += ["", "fps, one sample every 5 s, in order, NxK = N fps for K samples (%d samples):" % len(fps)]
        out += _runs(["%.0f" % float(v) for _, v in fps])
        vals = [float(v) for _, v in fps]
        low = min(range(len(vals)), key=vals.__getitem__)
        out.append("  lowest: sample %d (~%d s in), log line %d" % (low + 1, low * 5, fps[low][0] + 1))
        out.append("  last sample: " + lines[fps[-1][0]].strip())
        game = [l for l in lines if "] jogo: " in l]
        if game:
            out.append("  last game line: " + game[-1].strip())

    # ── blocos de crash e de travamento ──────────────────────────────────────
    for i in crashes[:1]:
        out += ["", "=" * 70, "CRASH (log line %d); lines before it:" % (i + 1)] + _context(lines, i)
        out += ["-" * 30] + _block(lines, i, n)
    kept = stalls if len(stalls) <= BLOCKS_KEPT else [stalls[0]] + stalls[-(BLOCKS_KEPT - 1):]
    for i in kept:
        end = next((j + 1 for j in range(i, n) if lines[j].startswith("[STALL] fim do despejo")), n)
        nxt = next((c for c in crashes if c > i), n)
        out += ["", "=" * 70, "FREEZE %d of %d (log line %d); lines before it:" % (stalls.index(i) + 1, len(stalls), i + 1)]
        out += _context(lines, i) + ["-" * 30] + _block(lines, i, min(end, nxt))
    if len(stalls) > len(kept):
        out.append("(%d other freezes are in the full log)" % (len(stalls) - len(kept)))

    # ── rastreios opcionais ──────────────────────────────────────────────────
    cri = [(i, l) for i, l in enumerate(lines) if l.startswith("[CRI]")]
    if cri:
        out += ["", "=" * 70, "[CRI] trace (DW4_CRI_TRACE=1): %d lines" % len(cri)]
        show = cri if len(cri) <= 80 else cri[:20] + [(-1, "  ...")] + cri[-60:]
        out += [l if i < 0 else "%7d: %s" % (i + 1, l) for i, l in show]

    # ── linhas de erro distintas ─────────────────────────────────────────────
    kinds = collections.OrderedDict()
    for i, l in enumerate(lines):
        if not ERRORS.search(l) or BENIGN.search(l) or PERF.search(l) or l.startswith(("[CRASH]", "[STALL]", "[CRI]")):
            continue
        key = NUMS.sub("#", l.strip())[:160]
        if key in kinds:
            kinds[key][0] += 1
            kinds[key][3] = i
        elif len(kinds) < 4 * ERROR_KINDS:
            kinds[key] = [1, i, l.strip()[:260], i]
    if kinds:
        out += ["", "=" * 70, "error-like lines, distinct (count, first log line, last log line, first example):"]
        for cnt, first, example, last in list(kinds.values())[:ERROR_KINDS]:
            out.append("  x%-6d %7d %7d  %s" % (cnt, first + 1, last + 1, example))
        if len(kinds) > ERROR_KINDS:
            out.append("  ... %d more kinds in the full log" % (len(kinds) - ERROR_KINDS))

    # ── comeco e fim ─────────────────────────────────────────────────────────
    # (linhas recuadas sem marca sao o mapa de memoria do toolkit, igual em toda sessao)
    head = [l for l in lines[:4000] if not NOISE.search(l) and not PERF.search(l)
            and (not l.startswith("  ") or TAG.match(l))][:HEAD_LINES]
    out += ["", "=" * 70, "start of the log (noise left out):"] + [l[:300] for l in head]
    out += ["", "=" * 70, "end of the log (last %d lines, as written):" % TAIL_LINES] + lines[-TAIL_LINES:]
    return out


def write_zip(dest: Path, report_text: str, logs: list, scrub) -> Path:
    """O anexo de um relato: o relatorio e os ultimos logs inteiros (no maximo
    os ultimos ZIP_LOG_MAX bytes de cada um), sem o nome da pasta pessoal. E um
    .zip porque e o formato que o GitHub aceita arrastado para dentro do issue."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.txt", report_text)
        for p in reversed(logs[-ZIP_LOGS:]):
            try:
                with open(p, "rb") as f:
                    f.seek(max(0, p.stat().st_size - ZIP_LOG_MAX))
                    z.writestr(p.name, scrub(f.read().decode("utf-8", "replace")))
            except OSError:
                continue
    return dest
