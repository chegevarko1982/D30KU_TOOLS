#!/usr/bin/env python3
"""Strict MSFS RPN stack-machine verifier for D30KU_GPU_V4_LOGIC in TU154M_2024_ext.xml."""
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
XML_PATH = ROOT/'wasm/logic/D30KU_GPU_V4_LOGIC.xml'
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
    comp = root if root.get('ID') == 'D30KU_GPU_V4_LOGIC' else None
    assert comp is not None, "Missing Component D30KU_GPU_V4_LOGIC"
    tmpl = comp.find("UseTemplate[@Name='ASOBO_GT_Update']")
    assert tmpl is not None, "Missing ASOBO_GT_Update"
    assert tmpl.findtext("FREQUENCY").strip() == "20"
    code = tmpl.findtext("UPDATE_CODE")
    assert "ELECTRICAL TOTAL LOAD AMPS" not in code
    assert "T154M_CMD" not in code
    return tokenize_rpn(code)


def test_equivalence():
    import json
    import subprocess
    tokens = load_update_code()
    frames, states, transitions = [], set(), set()
    for spawn in (0, 1):
        env = {'L:T154_HOST_READY':1, 'L:T154M_ST_GPU':1, 'L:T154_anim_gpu_present':1,
               'L:T154_switchers_eng_gpu_on':spawn, 'L:T154X_sim_custom_lights_small_apu_gen_on_new2':1,
               'L:T154X_sim_custom_lights_small_bus_connected_new':1,
               'L:D30KU_GPU_HEARTBEAT':9998}
        sim, absolute = 0., 1000.
        last = 0
        def step(n, dt=0.05, **changes):
            nonlocal last, sim, absolute
            env.update({'L:'+k:v for k,v in changes.items()})
            for _ in range(n):
                sim += 0.05
                absolute += dt
                env['E:ABSOLUTE TIME'] = absolute
                inputs = {k:v for k,v in env.items() if k.startswith('L:T154')}
                if sim == 0.05:
                    inputs['L:D30KU_GPU_HEARTBEAT'] = 9998
                exec_rpn(tokens,env)
                expected = {k:v for k,v in env.items() if k.startswith('L:D30KU_GPU_')}
                state = env.get('L:D30KU_GPU_STATE',0)
                states.add(state)
                if last!=state:
                    transitions.add((last,state))
                last = state
                frames.append(dict(reset=sim==0.05, times=[absolute,sim], inputs=inputs, expected=expected,
                                   n2=[env.get(f'A:TURB ENG N2:{i}',0) for i in (1,2,3)]))
        step(220)
        step(210,T154_switchers_eng_gpu_on=0)
        step(25,T154_switchers_eng_gpu_on=1)
        step(16,T154_switchers_eng_gpu_on=0)
        step(130,T154_switchers_eng_gpu_on=1)
        step(32,T154SND_inverters_LP=1,T154SND_vu6_run_LP=1,T154SND_air_cond_LP=1,
             T154_lights_landing_ext_set_L=1,T154_lights_landing_ext_set_R=1)
        env['A:TURB ENG N2:2']=83
        step(30,T154_switchers_eng_gen_2_on=1,T154_switchers_eng_apu_gen_on=1,
             T154X_sim_custom_gauges_eng_apu_rpm_new=98)
        step(14,T154_switchers_eng_gpu_on=0)
        step(35,T154_switchers_eng_gpu_on=1)
        step(2,T154M_ST_GPU=0,T154_anim_gpu_present=0)
        step(10,T154M_ST_GPU=1)
        step(202,T154M_ST_GPU=0)
        step(200,T154M_ST_GPU=1)
        step(6,T154_buttons_lamp_test_apu=1)
        step(16,T154_buttons_lamp_test_apu=0)
        for dt in (0.001, 2.5, -0.5):
            step(2,dt)
        step(7,T154SND_master_cut=1)
        step(10,T154_HOST_READY=0)
    assert states == {0,1,2,3,4}, states
    assert {(0,1),(1,2),(2,1),(2,3),(3,4),(4,1),(4,3)} <= transitions, transitions
    for target in (1,2,3,4):
        # Disconnect from every active state.
        for f in reversed(frames):
            if f['expected'].get('L:D30KU_GPU_STATE') == target:
                env = dict(f['expected']) | f['inputs']
                sim,absolute = f['times']
                last = target
                break
        begin = len(frames)
        env.update({f'A:TURB ENG N2:{i}':v for i,v in enumerate(f['n2'],1)})
        initial = dict(env)
        step(10,T154M_ST_GPU=0,T154_anim_gpu_present=0)
        frames[begin]['reset']=True
        frames[begin]['inputs'].update({k:v for k,v in initial.items() if k.startswith('L:D30KU_')})
        assert last==0, (target,last)
    assert {(1,0),(2,0),(3,0),(4,0)} <= transitions
    subprocess.run(['node',Path(__file__).with_name('test_bridge.js'),
                    ROOT/'DevMode/PackageSources/modules/d30ku_sound_bridge.wasm'],
                   input=json.dumps(frames),text=True,check=True)
    print('GPU transitions:', sorted(transitions))


if __name__ == '__main__':
    test_equivalence()
