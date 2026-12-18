// Standalone MSFS 2024 module. No panel callbacks or aircraft model dependencies.
#include <MSFS/MSFS.h>
#include <MSFS/MSFS_WindowsTypes.h>
#include <MSFS/MSFS_Vars.h>
#include <SimConnect.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <stddef.h>

namespace {
enum Op : uint16_t {
    READ, WRITE, SAMPLE, PUSH, LOAD, STORE, SAVE, JZ, JMP, DROP, NOT,
    ADD, SUB, MUL, DIV, MOD, MAXIMUM, MINIMUM, GT, LT, GE, LE, EQ, NE, BOTH, EITHER
};
struct Instruction { Op op; uint16_t arg; };
struct Program { int first, end, rate; };
struct Binding { int input, output; };
#include "programs.h"

constexpr int numVars = sizeof(names) / sizeof(*names);
constexpr int numPrograms = sizeof(programs) / sizeof(*programs);
HANDLE connection;
FsLVarId ids[numVars];
FsUnitId unit;
double nextTime[numPrograms], previous;
bool active;

struct Frame {
    double sample[5]; // Absolute time, simulation time, N2 for engines 1..3
    char title[256];
};

void execute(const Program& p, const Frame& frame) {
    // All operand and branch depths are checked by build_bridge.py.
    double stack[64], reg[50] = {};
    int top = 0;
    for (int pc = p.first; pc < p.end;) {
        const auto ins = code[pc++];
        const int arg = ins.arg;
        switch (ins.op) {
        case READ: {
            double value = 0;
            fsVarsLVarGet(ids[arg], unit, &value);
            stack[top++] = value;
            break;
        }
        case WRITE: fsVarsLVarSet(ids[arg], unit, stack[--top]); break;
        case SAMPLE: stack[top++] = frame.sample[arg]; break;
        case PUSH: stack[top++] = constants[arg]; break;
        case LOAD: stack[top++] = reg[arg]; break;
        case STORE: reg[arg] = stack[--top]; break;
        case SAVE: reg[arg] = stack[top-1]; break;
        case JZ: if (!stack[--top]) pc = arg; break;
        case JMP: pc = arg; break;
        case DROP: --top; break;
        case NOT: stack[top-1] = !stack[top-1]; break;
        default: {
            const double b = stack[--top];
            double& a = stack[top-1];
            switch (ins.op) {
            case ADD: a += b; break;
            case SUB: a -= b; break;
            case MUL: a *= b; break;
            case DIV: a /= b; break;
            case MOD: a = fmod(a, b); break;
            case MAXIMUM: a = a > b ? a : b; break;
            case MINIMUM: a = a < b ? a : b; break;
            case GT: a = a > b; break;
            case LT: a = a < b; break;
            case GE: a = a >= b; break;
            case LE: a = a <= b; break;
            case EQ: a = a == b; break;
            case NE: a = a != b; break;
            case BOTH: a = a && b; break;
            case EITHER: a = a || b; break;
            default: return;
            }
        }
        }
    }
}

bool matches(const char* title) {
    char normalized[7] = {};
    int j = 0;
    for (int i = 0; i < 256 && title[i] && j < 6; ++i) {
        char c = title[i];
        if (c == '-' || c == ' ') continue;
        normalized[j++] = (c >= 'a' && c <= 'z') ? c - 32 : c;
    }
    return !strcmp(normalized, "TU154M");
}

void update(const Frame& f) {
    // TITLE gates the entire module. HOST_READY/master_cut are handled inside
    // the LIVE programs, including their reset/fade paths when readiness drops.
    if (!matches(f.title)) { active = false; return; }
    const double now = f.sample[1];
    if (!isfinite(now)) return;
    if (!active || now < previous) {
        unit = fsVarsGetUnitId("number");
        if (unit == FS_INVALID_UNIT) return;
        for (int i = 0; i < numVars; ++i) {
            ids[i] = fsVarsRegisterLVar(names[i]);
            if (ids[i] == FS_VAR_INVALID_ID) return;
        }
        for (auto& t : nextTime) t = now;
        active = true;
    }
    else if (now == previous) return;
    previous = now;
    for (const auto& pair : bindings) {
        double value;
        if (fsVarsLVarGet(ids[pair.input], unit, &value) == FS_VAR_ERROR_NONE)
            fsVarsLVarSet(ids[pair.output], unit, value);
    }
    for (int i = 0; i < numPrograms; ++i) {
        if (now + 1e-7 < nextTime[i]) continue;
        execute(programs[i], f);
        const double period = 1.0 / programs[i].rate;
        nextTime[i] += period;
        if (nextTime[i] <= now + 1e-7) nextTime[i] = now + period;
    }
}

void CALLBACK dispatch(SIMCONNECT_RECV* msg, DWORD bytes, void*) {
    if (msg->dwID == SIMCONNECT_RECV_ID_EVENT_FILENAME || msg->dwID == SIMCONNECT_RECV_ID_EVENT) {
        active = false; // AircraftLoaded, including a reload of the same aircraft.
        return;
    }
    if (msg->dwID != SIMCONNECT_RECV_ID_SIMOBJECT_DATA ||
        bytes < sizeof(SIMCONNECT_RECV_SIMOBJECT_DATA) - sizeof(DWORD) + sizeof(Frame) - 2*sizeof(double)) return;
    auto* data = reinterpret_cast<SIMCONNECT_RECV_SIMOBJECT_DATA*>(msg);
    if (data->dwRequestID != 1 || data->dwDefineID != 1) return;
    Frame f;
    memcpy(&f.sample[2], &data->dwData, sizeof(f) - 2*sizeof(double));
    if (!matches(f.title)) { active = false; return; }
    const auto seconds = fsVarsGetUnitId("seconds");
    if (fsVarsEVarGet(fsVarsGetEVarId("ABSOLUTE TIME"), seconds, f.sample) ||
        fsVarsEVarGet(fsVarsGetEVarId("SIMULATION TIME"), seconds, f.sample + 1)) return;
    update(f);
}
}

extern "C" MSFS_CALLBACK void module_deinit() {
    if (connection) SimConnect_Close(connection);
    connection = 0;
    active = false;
}

extern "C" MSFS_CALLBACK void module_init() {
    if (connection || SimConnect_Open(&connection, "D30KU sound bridge", nullptr, 0, 0, 0) != 0) return;
    const char* vars[] = {"TURB ENG N2:1", "TURB ENG N2:2", "TURB ENG N2:3"};
    for (int i = 0; i < 3; ++i) {
        if (SimConnect_AddToDataDefinition(connection, 1, vars[i], "percent") != 0)
            return module_deinit();
    }
    if (SimConnect_AddToDataDefinition(connection, 1, "TITLE", nullptr, SIMCONNECT_DATATYPE_STRING256) ||
        SimConnect_SubscribeToSystemEvent(connection, 1, "AircraftLoaded") ||
        SimConnect_RequestDataOnSimObject(connection, 1, 1, SIMCONNECT_OBJECT_ID_USER, SIMCONNECT_PERIOD_SIM_FRAME) ||
        SimConnect_CallDispatch(connection, dispatch, nullptr)) module_deinit();
}
