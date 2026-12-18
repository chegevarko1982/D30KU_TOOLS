#!/usr/bin/env python3
"""Strict MSFS RPN stack-machine verifier for D30KU_GPU_V4_LOGIC in TU154M_2024_ext.xml."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

XML_PATH = Path(r"F:\D30KU_TOOLS\Tu154M-v0.5.5-Full\SDK-Dev\SDKProject\PackageSources\Model\TU154M_2024_ext.xml")
TOKEN_RE = re.compile(r"\([^)]+\)|if\{|els\{|\}|[^\s]+")


def tokenize_rpn(code: str):
    # Enforce MSFS RPN spacing rules around braces
    assert re.search(r"if\{\S", code) is None, "Missing space after if{"
    assert re.search(r"els\{\S", code) is None, "Missing space after els{"
    assert re.search(r"\S\}", code) is None, "Missing space before }"
    return TOKEN_RE.findall(code)


def exec_rpn(tokens, env):
    stack = []
    regs = [0.0] * 50

    def find_matching_close(idx):
        depth = 1
        while idx < len(tokens):
            t = tokens[idx]
            if t in ("if{", "els{"):
                depth += 1
            elif t == "}":
                depth -= 1
                if depth == 0:
                    return idx
            idx += 1
        raise SyntaxError("Unclosed block")

    def run_range(start, end):
        i = start
        while i < end:
            t = tokens[i]
            if t.startswith("(") and t.endswith(")"):
                inner = t[1:-1].strip()
                if inner.startswith(">"):
                    var = inner[1:].split(",")[0].strip()
                    env[var] = float(stack.pop())
                else:
                    var = inner.split(",")[0].strip()
                    stack.append(float(env.get(var, 0.0)))
            elif t == "if{":
                close_if = find_matching_close(i + 1)
                cond = stack.pop()
                has_els = close_if + 1 < end and tokens[close_if + 1] == "els{"
                close_els = find_matching_close(close_if + 2) if has_els else close_if
                if cond != 0.0:
                    run_range(i + 1, close_if)
                elif has_els:
                    run_range(close_if + 2, close_els)
                i = close_els
            elif t == "els{" or t == "}":
                raise SyntaxError(f"Unexpected {t} at {i}")
            elif t.startswith("sp") and t[2:].isdigit():
                regs[int(t[2:])] = float(stack.pop())
            elif t.startswith("s") and t[1:].isdigit():
                regs[int(t[1:])] = float(stack[-1])
            elif t.startswith("l") and t[1:].isdigit():
                stack.append(regs[int(t[1:])])
            elif t == "pop":
                stack.pop()
            elif t == "+":
                b, a = stack.pop(), stack.pop(); stack.append(a + b)
            elif t == "-":
                b, a = stack.pop(), stack.pop(); stack.append(a - b)
            elif t == "*":
                b, a = stack.pop(), stack.pop(); stack.append(a * b)
            elif t == "/":
                b, a = stack.pop(), stack.pop(); stack.append(a / b)
            elif t == "%":
                b, a = stack.pop(), stack.pop(); stack.append(a % b)
            elif t == "max":
                b, a = stack.pop(), stack.pop(); stack.append(max(a, b))
            elif t == "min":
                b, a = stack.pop(), stack.pop(); stack.append(min(a, b))
            elif t == ">":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if a > b else 0.0)
            elif t == "<":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if a < b else 0.0)
            elif t == ">=":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if a >= b else 0.0)
            elif t == "<=":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if a <= b else 0.0)
            elif t == "==":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if a == b else 0.0)
            elif t == "!=":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if a != b else 0.0)
            elif t == "and":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if (a != 0.0 and b != 0.0) else 0.0)
            elif t == "or":
                b, a = stack.pop(), stack.pop(); stack.append(1.0 if (a != 0.0 or b != 0.0) else 0.0)
            elif t == "!":
                a = stack.pop(); stack.append(1.0 if a == 0.0 else 0.0)
            else:
                stack.append(float(t))
            i += 1

    run_range(0, len(tokens))
    assert len(stack) == 0, f"Stack leak! Remaining stack: {stack}"


def load_update_code():
    tree = ET.parse(XML_PATH)
    root = tree.getroot()
    comp = root.find(".//Component[@ID='D30KU_GPU_V4_LOGIC']")
    assert comp is not None, "Missing Component D30KU_GPU_V4_LOGIC"
    tmpl = comp.find("UseTemplate[@Name='ASOBO_GT_Update']")
    assert tmpl is not None, "Missing ASOBO_GT_Update"
    assert tmpl.findtext("FREQUENCY").strip() == "20"
    code = tmpl.findtext("UPDATE_CODE")
    assert "ELECTRICAL TOTAL LOAD AMPS" not in code
    assert "T154M_CMD" not in code
    return tokenize_rpn(code)


def run_steps(tokens, env, seconds, dt=0.05):
    hist = []
    for _ in range(round(seconds / dt)):
        env["E:ABSOLUTE TIME"] = env.get("E:ABSOLUTE TIME", 1000.0) + dt
        exec_rpn(tokens, env)
        hist.append(dict(env))
    return hist


def main():
    tokens = load_update_code()

    # 1. Spawn directly into IDLE (no auto-off!) + full cycle
    env = {"E:ABSOLUTE TIME": 1000.0, "L:T154M_ST_GPU": 1, "L:T154_anim_gpu_present": 1, "L:T154_switchers_eng_gpu_on": 0}
    exec_rpn(tokens, env)
    assert env["L:D30KU_GPU_HEARTBEAT"] == 1
    assert env["L:D30KU_GPU_STATE"] == 1 and env["L:D30KU_GPU_ACTIVE"] == 1
    assert env["L:D30KU_GPU_IDLE_GAIN"] == 1.0 and env["L:D30KU_GPU_RUN_GAIN"] == 0.0
    assert env["L:D30KU_GPU_LOAD"] == 0.0

    # RAP ON -> RAMP_UP (4.5s) -> RUN
    env["L:T154_switchers_eng_gpu_on"] = 1
    env["L:T154X_sim_custom_lights_small_bus_connected_new"] = 1
    h_up1 = run_steps(tokens, env, 0.2)
    assert env["L:D30KU_GPU_STATE"] == 2 and env["L:D30KU_GPU_RAMP_UP_TRIG"] == 1
    run_steps(tokens, env, 4.6)
    assert env["L:D30KU_GPU_STATE"] == 3 and env["L:D30KU_GPU_RAMP_UP_TRIG"] == 0
    assert env["L:D30KU_GPU_RUN_GAIN"] > 0.99 and env["L:D30KU_GPU_IDLE_GAIN"] < 0.01
    assert 0.06 < env["L:D30KU_GPU_LOAD"] < 0.10

    # Heavy consumer load step -> negative governor dip then settles high
    for k in ("L:T154SND_vu6_run_LP", "L:T154SND_inverters_LP", "L:T154SND_inverters_res_LP",
              "L:T154SND_po_run_LP", "L:T154SND_air_cond_LP", "L:T154SND_lights_noise_LP",
              "L:T154_lights_landing_ext_set_L", "L:T154_lights_landing_ext_set_R",
              "L:T154_switchers_console_buster_on_1", "L:T154_switchers_console_buster_on_2"):
        env[k] = 1
    h_jump = run_steps(tokens, env, 0.4)
    min_dip = min(h["L:D30KU_GPU_DIP"] for h in h_jump)
    assert min_dip < -0.4, f"Expected negative dip, got {min_dip}"
    run_steps(tokens, env, 4.5)
    assert env["L:D30KU_GPU_LOAD"] > 0.85 and abs(env["L:D30KU_GPU_DIP"]) < 0.05

    # Own generator sharing (APU gen ON @ 98% RPM halves GPU share)
    env["L:T154_switchers_eng_apu_gen_on"] = 1
    env["L:T154X_sim_custom_gauges_eng_apu_rpm_new"] = 98
    run_steps(tokens, env, 5.0)
    assert 0.40 < env["L:D30KU_GPU_LOAD"] < 0.55, env["L:D30KU_GPU_LOAD"]
    env["L:T154_switchers_eng_apu_gen_on"] = 0

    # Load drop -> positive recovery dip
    for k in ("L:T154SND_vu6_run_LP", "L:T154SND_inverters_LP", "L:T154SND_inverters_res_LP",
              "L:T154SND_po_run_LP", "L:T154SND_air_cond_LP", "L:T154SND_lights_noise_LP",
              "L:T154_lights_landing_ext_set_L", "L:T154_lights_landing_ext_set_R",
              "L:T154_switchers_console_buster_on_1", "L:T154_switchers_console_buster_on_2"):
        env[k] = 0
    h_drop = run_steps(tokens, env, 0.45)
    max_dip = max(h["L:D30KU_GPU_DIP"] for h in h_drop)
    assert max_dip > 0.15, f"Expected positive recovery dip, got {max_dip}"

    # RAP OFF -> RAMP_DOWN (9.0s) -> IDLE
    env["L:T154_switchers_eng_gpu_on"] = 0
    run_steps(tokens, env, 0.2)
    assert env["L:D30KU_GPU_STATE"] == 4 and env["L:D30KU_GPU_RAMP_DN_TRIG"] == 1
    run_steps(tokens, env, 9.2)
    assert env["L:D30KU_GPU_STATE"] == 1 and env["L:D30KU_GPU_IDLE_GAIN"] > 0.99 and env["L:D30KU_GPU_LOAD"] < 0.01

    # GPU disconnect -> 2.0s fade out -> ACTIVE=0, then reconnect -> 1.5s fade in
    env["L:T154M_ST_GPU"] = 0; env["L:T154_anim_gpu_present"] = 0
    run_steps(tokens, env, 1.0)
    assert env["L:D30KU_GPU_STATE"] == 0 and env["L:D30KU_GPU_ACTIVE"] == 1 and 0.4 < env["L:D30KU_GPU_IDLE_GAIN"] < 0.6
    run_steps(tokens, env, 1.2)
    assert env["L:D30KU_GPU_ACTIVE"] == 0 and env["L:D30KU_GPU_IDLE_GAIN"] == 0.0

    env["L:T154M_ST_GPU"] = 1; env["L:T154_anim_gpu_present"] = 1
    run_steps(tokens, env, 1.7)
    assert env["L:D30KU_GPU_STATE"] == 1 and env["L:D30KU_GPU_ACTIVE"] == 1 and env["L:D30KU_GPU_IDLE_GAIN"] > 0.99

    # 2. Spawn directly into RUN if RAP already ON
    env2 = {"E:ABSOLUTE TIME": 2000.0, "L:T154M_ST_GPU": 1, "L:T154_switchers_eng_gpu_on": 1}
    exec_rpn(tokens, env2)
    assert env2["L:D30KU_GPU_STATE"] == 3 and env2["L:D30KU_GPU_ACTIVE"] == 1 and env2["L:D30KU_GPU_RUN_GAIN"] == 1.0

    # 3. Interrupted transitions
    env3 = {"E:ABSOLUTE TIME": 3000.0, "L:T154M_ST_GPU": 1, "L:T154_switchers_eng_gpu_on": 0}
    exec_rpn(tokens, env3)
    env3["L:T154_switchers_eng_gpu_on"] = 1
    run_steps(tokens, env3, 1.5)
    assert env3["L:D30KU_GPU_STATE"] == 2
    env3["L:T154_switchers_eng_gpu_on"] = 0
    run_steps(tokens, env3, 0.8)
    assert env3["L:D30KU_GPU_STATE"] == 1 and env3["L:D30KU_GPU_IDLE_GAIN"] > 0.95

    env3["L:T154_switchers_eng_gpu_on"] = 1
    run_steps(tokens, env3, 4.7)
    assert env3["L:D30KU_GPU_STATE"] == 3
    env3["L:T154_switchers_eng_gpu_on"] = 0
    run_steps(tokens, env3, 2.0)
    assert env3["L:D30KU_GPU_STATE"] == 4
    env3["L:T154_switchers_eng_gpu_on"] = 1
    run_steps(tokens, env3, 0.8)
    assert env3["L:D30KU_GPU_STATE"] == 3 and env3["L:D30KU_GPU_RUN_GAIN"] > 0.95

    print("PASS: all MSFS RPN GPU V4 tests (stack depth == 0 every tick, spawn-IDLE/RUN, full V4 cycle, consumer load+dip, gen sharing, disconnect/reconnect, interrupted ramps)")


if __name__ == "__main__":
    main()
