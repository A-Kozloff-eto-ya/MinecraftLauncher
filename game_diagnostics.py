"""Classify a bounded tail of the game's own log. Keep log content on this PC."""
import re


_RULES = (
    (r"UnsupportedClassVersionError|compiled by a more recent version|requires (?:a )?Java (?:version )?\d+|Java version mismatch",
     "Версия Java не подходит", "Проверь путь к Java в общих настройках. Очисти его, чтобы вернуть автоматический выбор.", "settings"),
    (r"OutOfMemoryError|Could not reserve enough space|insufficient memory|Native memory allocation .* failed",
     "Не хватило памяти", "Закрой лишние программы и проверь лимит памяти сборки. Оставь часть памяти для Windows.", "memory"),
    (r"requires .*?(?:which is missing|not installed)|missing (?:mandatory |required )?dependencies|MissingModsException|ModResolutionException:.*requires",
     "Не хватает зависимости мода", "Проверь обязательные библиотеки в журнале. Установи недостающие моды для этой версии игры.", "mods"),
    (r"incompatible mod|duplicate mod|duplicatemodsfound|mod resolution encountered|modloadingexception|mixinapplyerror|mixintransformererror",
     "Возможен конфликт модов", "Проверь версии модов и загрузчика. Если сбой начался после обновления, в «Контенте» проверь доступность отката.", "mods"),
    (r"invalid or corrupt jar|zip END header not found|ZipException|Could not find or load main class|ClassNotFoundException: net\.minecraft\.",
     "Не удалось прочитать игровые файлы", "Проверь файлы игры. Если в журнале указан JAR мода, переустанови его отдельно.", "repair"),
    (r"GLFW error 65542|does not appear to support OpenGL|failed to create window",
     "Не удалось открыть окно игры", "Проверь, какой графический адаптер используется, и версию его драйвера.", "log"),
)


def diagnose(log):
    for pattern, title, advice, action in _RULES:
        if re.search(pattern, log, re.IGNORECASE):
            return {"title": title, "advice": advice, "action": action}
    return {"title": "Minecraft завершился с ошибкой",
            "advice": "Причину определить не удалось. Открой журнал и проверь последние сообщения об ошибках.",
            "action": "log"}


def diagnose_game(directory, stdout, started=None):
    """Use only logs touched by this launch, with a bounded read per file."""
    from build_profiles import is_link
    output = directory / "stdout.log"
    if not output.is_file():
        return diagnose(stdout)
    cutoff = started if started is not None else output.stat().st_mtime - 2
    reports = directory / "crash-reports"
    sources = []
    if reports.is_dir() and not is_link(reports):
        newest = max((p for p in reports.glob("*.txt") if p.is_file() and not is_link(p)),
                     key=lambda p: p.stat().st_mtime, default=None)
        if newest:
            sources.append(newest)
    logs = directory / "logs"
    if logs.is_dir() and not is_link(logs):
        sources.append(logs / "latest.log")
    data = []
    for path in sources:
        if path.is_file() and not is_link(path) and path.stat().st_mtime >= cutoff:
            with path.open("rb") as stream:
                start = stream.read(96_000)
                stream.seek(max(stream.tell(), path.stat().st_size - 240_000))
                data.append((path.name, (start + stream.read(240_000)).decode("utf-8", "replace")))
    data.append(("stdout.log", stdout))
    for name, log in data:
        match = re.search(r"""(?:provided by|from mod|failed to load mod|suspected mod(?:s)?\s*:\s*|Mod File:\s*(?:.*[\\/])?|Mod ID:\s*|Mixin apply for mod)\s*['"]?([a-z0-9._+-]{2,120})""", log, re.I)
        result = diagnose(log)
        if match and result["action"] in ("mods", "log"):
            result.update(title="Возможная проблема с модом", action="mods",
                          advice=f"Проверь «{match[1]}» и его зависимости. Источник — {name}.")
        if result["action"] != "log":
            return result
    return diagnose(stdout)
