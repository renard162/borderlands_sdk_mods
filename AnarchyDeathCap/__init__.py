"""Experimental respawn logic for renard162's Anarchy Death Cap."""

import re
from dataclasses import dataclass
from time import monotonic

from mods_base import (
    BoolOption,
    HiddenOption,
    HookType,
    SliderOption,
    build_mod,
    get_pc,
    hook,
)
from unrealsdk import find_object
from unrealsdk.hooks import Type

__version__ = "1.2.2b9"
__author__ = "renard162"


# =====================================================
# Skill paths and recovery timing
# =====================================================
ROOT = "GD_Tulip_Mechromancer_Skills."
ANARCHY_PATH = ROOT + "EmbraceChaos.Anarchy"
RA_PATH = ROOT + "EmbraceChaos.RationalAnarchist"
STACKS = ROOT + "Misc.Att_Anarchy_NumberOfStacks"
CAP = ROOT + "Misc.Att_Anarchy_StackCap"
ANARCHY_SKILL = re.compile(re.escape(ANARCHY_PATH) + r"(?!\w)")
RA_SKILL = re.compile(re.escape(RA_PATH) + r"(?!\w)")
RESURRECTED = 34  # ESkillEventType.SEVT_PlayerResurrected in BL2
SAVE_WINDOW = 15.0
DEATH_WINDOW = 45.0
RESPAWN_WINDOW = 20.0
CHECK_INTERVAL = 0.10
STABLE_ZERO = 0.50
CHECK_AFTER = 0.5


# =====================================================
# Recovery and session state
# =====================================================
@dataclass
class Restore:
    phase: str = "idle"
    snapshot: int = 0
    rational: bool = False
    target: int = 0
    old_pawn: str = ""
    since: float = 0.0
    save: str = ""
    next_check: float = 0.0
    last_live: int | None = None
    candidate: tuple[str, int] | None = None
    zero_since: float | None = None
    last_reason: str = ""
    controller: str = ""


job = Restore()
session_file = ""
load_checked = False
quitting = False
awaiting_tree = False
pending_load = ""
watching_event = False
watching_ticks = False
writing = False


# =====================================================
# Mod options
# =====================================================
@BoolOption(
    identifier="Requires Rational Anarchist",
    value=True,
    description="Limit stack loss only if Rational Anarchist is invested.",
    true_text="Yes",
    false_text="No",
)
def requires_ra(opt, value):
    opt.value = value
    update_description()


@SliderOption(
    identifier="Max stacks to lose on death",
    value=50,
    min_value=0,
    max_value=600,
    step=5,
    description="Maximum Anarchy stacks lost upon death.",
)
def loss_limit(opt, value):
    opt.value = int(value)
    update_description()


persist = BoolOption(
    identifier="Persists on game quit",
    value=True,
    description=(
        "Restore saved Anarchy stacks on load without a death penalty."
        " Rational Anarchist raises saved amounts from 1 to 24 to 25."
    ),
    true_text="Yes",
    false_text="No",
)
debug = BoolOption(
    identifier="Debug Mode",
    value=False,
    description="Log [ADC] events, write readback and one later check on a local event.",
    true_text="On",
    false_text="Off",
)
cache = HiddenOption("persistent_anarchy_data", {})


# =====================================================
# Debug logging and stack verification
# =====================================================
def log(message, *, force=False):
    if force or debug.value:
        line = f"[ADC] {message}"
        try:
            from unrealsdk import logging

            logging.info(line)
        except (ImportError, AttributeError):
            print(line)


def trace_skills(pc, label):
    """Best-effort inspection only. A BPD or timer may not appear as an active skill."""
    if not debug.value:
        return
    try:
        manager = probe(pc, "GetSkillManager", "SkillManager")
        active = getattr(manager, "ActiveSkills", None)
        if active is None:
            log(f"{label} active skill list unavailable")
            return
        names = set()
        for item in active:
            owner = getattr(item, "SkillInstigator", None)
            if owner is not None and owner != pc and owner != pc.Pawn:
                continue
            definition = str(getattr(item, "Definition", item))
            if ROOT in definition or any(
                word in definition.lower()
                for word in ("anarchy", "discord", "injured", "bleedout")
            ):
                names.add(definition.split(".")[-1].strip("'"))
        log(f"{label} active skills={sorted(names)}")
    except Exception as exc:
        log(f"{label} active skill inspection unavailable {exc!r}")


def inspect_later(pc, trigger):
    """One read-only observation on a later local event, if one occurs."""
    if writing or job.phase != "observe" or expired():
        return
    if not debug.value or save_id(pc) != job.save:
        clear("observation cancelled")
        return
    elapsed = monotonic() - job.since
    if elapsed < CHECK_AFTER:
        return
    expected = job.target
    clear("observed")
    try:
        live = value(pc)
        log(
            f"verify trigger={trigger} after={elapsed:.2f}s expected={expected} live={live}"
        )
        if live != expected:
            trace_skills(pc, "follow-up")
    except Exception as exc:
        log(f"follow-up unavailable {exc!r}")


# =====================================================
# Rational Anarchist description
# =====================================================
description_enabled = False
description_suffix = ""


def rational_anarchist_bonus(loss: int) -> str:
    if loss == 0:
        return (
            "Additionally, you no longer lose stacks of [skill]Anarchy[-skill] "
            "when you die."
        )
    return (
        f"You lose no more than {loss} [skill]Anarchy[-skill] stacks upon death. "
        "You respawn with at least 25 stacks."
    )


def update_description():
    global description_suffix
    try:
        skill = find_object("SkillDefinition", RA_PATH)
        if skill is None or not skill.SkillDescription:
            return

        # Keep the game's current text, including changes made by other mods.
        current = skill.SkillDescription
        base = current.removesuffix(description_suffix)
        suffix = ""
        if description_enabled and requires_ra.value:
            suffix = " " + rational_anarchist_bonus(int(loss_limit.value))

        if current != base + suffix:
            skill.SkillDescription = base + suffix
        description_suffix = suffix
    except (AttributeError, ValueError, RuntimeError, LookupError):
        # Gaige's package may be unloaded in the main menu.
        return


# =====================================================
# Local player, skills and Anarchy attributes
# =====================================================
def local_pawn(pc, pawn):
    if pc is None or pawn is None:
        return False
    owner = getattr(pawn, "Controller", None)
    return pawn == pc.Pawn or (pc.Pawn is None and owner == pc)


def probe(obj, *names):
    """Return a supported zero-argument getter or property, without guessing its value."""
    for name in names:
        try:
            item = getattr(obj, name, None)
            if item is not None:
                return item() if callable(item) else item
        except (TypeError, RuntimeError, AttributeError, ValueError):
            continue
    return None


def skills(pc):
    tree = getattr(pc, "PlayerSkillTree", None)
    rows = getattr(tree, "Skills", None)
    if not rows:
        save = probe(pc, "GetCachedSaveGame")
        rows = getattr(save, "SkillData", None)
    anarchy = rational = False
    for row in rows or ():
        if not getattr(row, "Grade", 0):
            continue
        path = str(row.Definition)
        if ANARCHY_SKILL.search(path):
            anarchy = row.Grade > 0
        elif RA_SKILL.search(path):
            rational = row.Grade > 0
    return anarchy, rational


def value(pc, path=STACKS):
    return int(find_object("DesignerAttributeDefinition", path).GetValue(pc)[0])


# =====================================================
# Save file and persistent stacks
# =====================================================
def save_id(pc):
    try:
        return pc.GetWillowGlobals().GetWillowSaveGameManager().LastLoadedFilePath or ""
    except (AttributeError, RuntimeError, ValueError):
        return ""


def store_stacks(key, count):
    if not key:
        return
    data = dict(cache.value)
    if count > 0:
        data[key] = int(count)
    else:
        data.pop(key, None)
    previous = cache.value
    cache.value = data
    try:
        cache.save()
    except Exception:
        cache.value = previous
        raise


# =====================================================
# Session management
# =====================================================
def bind_save(pc):
    global session_file, load_checked
    key = save_id(pc)
    if key and key != session_file:
        if session_file:
            clear("save changed")
            load_checked = False
        session_file = key
    return key


def reset_session(reason):
    global session_file, load_checked, quitting, awaiting_tree, pending_load
    pending_load = ""
    awaiting_tree = False
    quitting = False
    clear(reason)
    session_file = ""
    load_checked = False


# =====================================================
# Temporary hooks and recovery cleanup
# =====================================================
def watch_skills():
    global watching_event
    if not watching_event:
        on_skill_event.enable()
        watching_event = True


def stop_event_watch():
    global watching_event
    if watching_event:
        watching_event = False
        on_skill_event.disable()


def stop_ticks(reason):
    global watching_ticks
    if watching_ticks:
        RESPAWN_TICK.disable()
        watching_ticks = False
        log(f"PlayerTick OFF reason={reason} elapsed={monotonic() - job.since:.2f}s")


def clear(reason):
    global job
    stop_ticks(reason)
    stop_event_watch()
    if job.phase != "idle":
        log(f"{job.phase} end={reason} target={job.target}")
    job = Restore()


def expired():
    if job.phase == "idle":
        return False
    if job.phase == "load" and job.next_check == 0:
        # Loading screens can block every player tick for longer than SAVE_WINDOW.
        return False
    limit = {
        "ffyl": 120.0,
        "death": DEATH_WINDOW,
        "respawn": RESPAWN_WINDOW,
        "observe": SAVE_WINDOW,
        "load": SAVE_WINDOW,
    }[job.phase]
    if monotonic() - job.since <= limit:
        return False
    clear(f"{job.phase} timeout after {monotonic() - job.since:.2f}s")
    return True


# =====================================================
# Stack calculation and one-time restoration
# =====================================================
def restore_target(count, rational, loss=0):
    """Only death incurs a penalty. Apply the skill minimum after any loss."""
    return max(25 if rational else 0, count - loss)


def wait_for(reason):
    job.zero_since = None
    job.candidate = None
    if reason != job.last_reason:
        job.last_reason = reason
        log(f"wait={reason}")


def apply_once(pc, key, cap, trigger):
    """Disarm before invoking game code, even on nested callbacks or write errors."""
    global job, writing, pending_load
    source = job.phase
    requested = min(job.target, cap)
    stop_ticks("applying")
    writing = True
    try:
        attr = find_object("DesignerAttributeDefinition", STACKS)
        attr.SetAttributeBaseValue(pc, requested)
        actual = value(pc)
        log(
            f"apply source={source} trigger={trigger} requested={requested} actual={actual}",
            force=actual != requested,
        )
        trace_skills(pc, "after write")
        if source == "load" and actual == requested:
            pending_load = ""
            store_stacks(key, 0)
        if source == "respawn" and debug.value:
            # Read-only, opportunistic verification. Never re-enable the tick hook.
            job = Restore(
                phase="observe", target=requested, since=monotonic(), save=key
            )
            watch_skills()
        else:
            clear("write complete")
    except Exception as exc:
        clear("write/readback failed")
        log(f"write/readback error trigger={trigger} error={exc!r}", force=True)
    finally:
        writing = False


# =====================================================
# Restore saved stacks on character load
# =====================================================
def begin_load(pc, trigger):
    """Only a local load event with a matching saved count can start the hook."""
    global job, load_checked, watching_ticks, pending_load
    if writing or quitting or job.phase != "idle" or load_checked or not persist.value:
        return
    key = save_id(pc)
    if not key:
        log(f"load trigger={trigger} waiting for save path")
        return
    try:
        count = int(cache.value.get(key, 0))
        log(f"load trigger={trigger} save={key!r} cached={count}")
        if count <= 0:
            if trigger == "save_post":
                load_checked = True
            return
        pending_load = key
        job = Restore(
            phase="load",
            snapshot=count,
            target=count,
            save=key,
            since=monotonic(),
            controller=str(pc),
        )
        RESPAWN_TICK.enable()
        watching_ticks = True
        load_checked = True
        log(f"load PlayerTick ON timeout={SAVE_WINDOW:g}s")
    except Exception as exc:
        clear("load setup failed")
        log(f"load setup failed {exc!r}", force=True)


def sample_load(pc, now):
    """Do not consume the saved count while the character is being built."""
    global awaiting_tree, pending_load
    if not persist.value:
        clear("persistence disabled")
        return
    key = save_id(pc)
    if not key:
        wait_for("save identity")
        return
    if key != job.save:
        clear("different save")
        return
    pawn = pc.Pawn
    if pawn is None or getattr(pawn, "bDeleteMe", False):
        wait_for("local pawn")
        return
    try:
        if probe(pawn, "IsInjured", "bIsInjured") or probe(pawn, "IsDead", "bIsDead"):
            wait_for("pawn recovery")
            return
        hp = probe(pawn, "GetHealth", "Health")
        hp = getattr(hp, "CurrentValue", hp)
        if isinstance(hp, (int, float)) and hp <= 0:
            wait_for("positive health")
            return
        if not getattr(getattr(pc, "PlayerSkillTree", None), "Skills", None):
            wait_for("skill tree")
            return
        anarchy, rational = skills(pc)
        if not anarchy:
            wait_for("Anarchy")
            return
        cap = value(pc, CAP)
        if cap <= 0:
            wait_for("positive cap")
            return
        live = value(pc)
    except (AttributeError, RuntimeError, LookupError, ValueError, TypeError) as exc:
        wait_for(f"character data ({type(exc).__name__})")
        return
    job.last_live = live
    if live > 0:
        # A trailing save from the previous session can still see its old stacks.
        # Only a new session may retry. Never replay this on a later autosave.
        pending_load = ""
        clear(f"preserving live stacks={live}")
        return
    target = restore_target(job.snapshot, rational)
    candidate = (str(pawn), cap)
    if job.zero_since is None or candidate != job.candidate or target != job.target:
        job.target = target
        job.candidate = candidate
        job.zero_since = now
        log(f"load ready saved={job.snapshot} RA={rational} cap={cap} target={target}")
        return
    if now - job.zero_since >= STABLE_ZERO:
        awaiting_tree = False
        apply_once(pc, key, cap, "stable_load")


# =====================================================
# Wait for native stack loss after death
# =====================================================
def sample_respawn(pc, now):
    key = save_id(pc)
    if not key:
        wait_for("save identity")
        return
    if job.save and job.save != key:
        clear("different save")
        return
    job.save = key
    pawn = pc.Pawn
    if pawn is None or getattr(pawn, "bDeleteMe", False):
        wait_for("pawn")
        return
    live = value(pc)
    previous = job.last_live
    job.last_live = live
    if live > 0:
        if previous is not None and live > previous:
            clear(f"preserving new stacks={live}")
            return
        if previous is None:
            log(f"initial live={live} target={job.target}")
        wait_for("native stack loss")
        return
    if probe(pawn, "IsInjured", "bIsInjured") or probe(pawn, "IsDead", "bIsDead"):
        wait_for("pawn recovery")
        return
    hp = probe(pawn, "GetHealth", "Health")
    hp = getattr(hp, "CurrentValue", hp)
    if isinstance(hp, (int, float)) and hp <= 0:
        wait_for("positive health")
        return
    cap = value(pc, CAP)
    if cap <= 0:
        wait_for("positive cap")
        return
    candidate = (str(pawn), cap)
    if job.zero_since is None or candidate != job.candidate:
        job.candidate = candidate
        job.zero_since = now
        job.last_reason = ""
        log(f"zero live=0 cap={cap} elapsed={now - job.since:.2f}s pawn={pawn}")
        return
    if now - job.zero_since >= STABLE_ZERO:
        apply_once(pc, key, cap, "stable_zero")


# =====================================================
# Temporary PlayerTick for load and respawn
# =====================================================
def on_respawn_tick(caller, params, ret, func):
    # This function has no decorator and is not in build_mod(hooks=...).
    # Armed only by a pending session restore or local resurrection.
    if job.phase not in ("respawn", "load") or not watching_ticks:
        stop_ticks("inactive")
        return
    try:
        now = monotonic()
        if job.phase == "load" and job.next_check == 0:
            job.since = now
            job.next_check = now
        window = SAVE_WINDOW if job.phase == "load" else RESPAWN_WINDOW
        if now - job.since >= window:
            log(
                f"{job.phase} timeout last_live={job.last_live} wait={job.last_reason} target={job.target}",
                force=True,
            )
            clear("timeout")
            return
        if now < job.next_check:
            return
        pc = get_pc()
        if pc is None or str(pc) != job.controller:
            clear("controller changed")
            return
        if caller != pc:
            return
        job.next_check = now + CHECK_INTERVAL
        if job.phase == "load":
            sample_load(pc, now)
        else:
            sample_respawn(pc, now)
    except Exception as exc:
        log(f"{job.phase} check failed {exc!r}", force=True)
        clear("check failed")


RESPAWN_TICK = HookType(
    on_respawn_tick,
    hook_identifier="AnarchyDeathCap:temporary_respawn",
    hook_funcs=[("WillowGame.WillowPlayerController:PlayerTick", Type.POST)],
)


# =====================================================
# Hooks for skill tree initialization and saving
# =====================================================
@hook("WillowGame.PlayerSkillTree:Initialize", Type.POST_UNCONDITIONAL)
def on_initialize(tree, params, ret, func):
    global load_checked, awaiting_tree
    if writing or quitting or job.phase not in ("idle", "load"):
        return
    pc = get_pc()
    if pc is None or tree != getattr(pc, "PlayerSkillTree", None):
        return
    update_description()
    bind_save(pc)
    if awaiting_tree:
        # A late save from the outgoing character may have run after quit.
        awaiting_tree = False
        if job.phase == "idle":
            load_checked = False
    if job.phase == "load":
        wait_for("skill tree initialized")
    else:
        begin_load(pc, "skill_tree")


@hook("WillowGame.WillowPlayerController:SaveGame", Type.POST_UNCONDITIONAL)
def on_save_game(pc, params, ret, func):
    if writing or quitting or pc != get_pc():
        return
    key = bind_save(pc)
    expired()
    if job.phase != "idle":
        log(
            f"SaveGame POST phase={job.phase} snapshot={job.snapshot} target={job.target}"
        )
        if job.phase == "observe":
            inspect_later(pc, "save_post")
        return
    if not key or load_checked:
        return
    update_description()
    begin_load(pc, "save_post")


# =====================================================
# Hooks for Fight For Your Life, death and resurrection
# =====================================================
@hook("WillowGame.WillowPlayerPawn:SetupPlayerInjuredState", Type.PRE)
def on_ffyl(pawn, params, ret, func):
    global load_checked, job, awaiting_tree, pending_load
    pc = get_pc()
    if writing or not local_pawn(pc, pawn):
        return
    key = bind_save(pc)
    if (
        job.phase == "ffyl"
        and job.old_pawn == str(pawn)
        and monotonic() - job.since < 0.25
    ):
        log("duplicate FFYL ignored")
        return
    clear("new FFYL")
    pending_load = ""
    awaiting_tree = False
    load_checked = True
    anarchy, rational = skills(pc)
    if not anarchy or (requires_ra.value and not rational):
        log(
            f"FFYL skipped Anarchy={anarchy} RA={rational} required={requires_ra.value}"
        )
        return
    stacks = value(pc)
    job = Restore(
        phase="ffyl",
        since=monotonic(),
        snapshot=stacks,
        rational=rational,
        old_pawn=str(pawn),
        save=key or session_file,
    )
    log(
        f"FFYL snapshot={stacks} RA={rational} required={requires_ra.value} pawn={pawn}"
    )


@hook("WillowGame.WillowPlayerPawn:StartInjuredDeathSequence", Type.PRE)
def on_death(pawn, params, ret, func):
    pc = get_pc()
    if writing or not local_pawn(pc, pawn):
        return
    key = bind_save(pc)
    if expired() or job.phase != "ffyl" or job.old_pawn != str(pawn):
        log(f"death ignored phase={job.phase} no matching FFYL")
        return
    loss = int(loss_limit.value)
    target = restore_target(job.snapshot, job.rational, loss)
    log(f"death snapshot={job.snapshot} loss={loss} target={target}")
    if not target:
        clear("no stacks to restore")
        return
    job.phase = "death"
    job.target = target
    job.since = monotonic()
    job.save = job.save or key
    watch_skills()


@hook("WillowGame.SkillEffectManager:NotifySkillEvent", Type.POST_UNCONDITIONAL)
def on_skill_event(manager, params, ret, func):
    global watching_ticks
    if writing or expired() or job.phase not in ("death", "observe"):
        return
    pc = get_pc()
    if pc is None or getattr(params, "EventInstigator", None) != pc:
        return
    event = getattr(params, "EventType", None)
    if event is None:
        return
    if job.phase == "observe":
        if int(event) != RESURRECTED:
            inspect_later(pc, "skill")
        return
    if int(event) != RESURRECTED:
        return
    stop_event_watch()
    job.phase = "respawn"
    job.since = monotonic()
    job.controller = str(pc)
    try:
        RESPAWN_TICK.enable()
        watching_ticks = True
        log(
            f"SEVT_PlayerResurrected target={job.target} PlayerTick ON timeout={RESPAWN_WINDOW:g}s"
        )
    except Exception as exc:
        clear("unable to register temporary hook")
        log(f"PlayerTick registration failed {exc!r}", force=True)


# =====================================================
# Hooks for saving stacks on exit
# =====================================================
@hook("WillowGame.WillowPlayerController:ReturnToTitleScreen", Type.PRE)
def on_quit(pc, params, ret, func):
    global quitting
    if writing or quitting or pc != get_pc():
        return
    quitting = True
    try:
        if not persist.value:
            log("quit skipped: persistence disabled")
            return
        current = save_id(pc)
        key = current or session_file
        if not key or (session_file and key != session_file):
            log(f"quit skipped: save={current!r} session={session_file!r}", force=True)
            return
        if job.phase == "load":
            log("quit during load: keeping pending snapshot")
            return
        expired()
        if job.phase in ("death", "respawn"):
            count = job.target
        else:
            # The skill tree can already be gone at ReturnToTitleScreen.
            # A positive count is sufficient. Recheck eligibility at load time.
            count = value(pc)
            if count <= 0 and pending_load == key:
                log("quit after incomplete load: keeping pending snapshot")
                return
            if count <= 0 and key not in cache.value:
                log(f"quit save={key!r} stacks=0")
                return
        store_stacks(key, count)
        log(f"quit stored save={key!r} stacks={count} fallback={not current}")
    except Exception as exc:
        log(f"quit save failed {exc!r}", force=True)
    finally:
        clear("quit")


@hook("WillowGame.WillowPlayerController:ReturnToTitleScreen", Type.POST_UNCONDITIONAL)
def on_quit_done(pc, params, ret, func):
    # Ignore SaveGame calls nested inside the exit operation.
    global awaiting_tree
    if quitting:
        reset_session("returned to title")
        awaiting_tree = True


# =====================================================
# Mod lifecycle and registration
# =====================================================
def enable():
    global description_enabled
    description_enabled = True
    reset_session("enabled")
    update_description()
    log(
        f"enabled {__version__} temporary PlayerTick OFF persist={persist.value}",
        force=True,
    )


def disable():
    global description_enabled
    description_enabled = False
    reset_session("disabled")
    update_description()


mod = build_mod(
    name="Anarchy Death Cap (Beta 9)",
    version="1.2.2 beta 9",
    on_enable=enable,
    on_disable=disable,
    hooks=[on_initialize, on_save_game, on_ffyl, on_death, on_quit, on_quit_done],
    options=[loss_limit, requires_ra, persist, debug, cache],
)
