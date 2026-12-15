/* An equivalent-circuit battery cell as an FMI 2.0 co-simulation FMU.

   The tables come from model_data.h, which export_fmu.py writes from a twin. The circuit is an open-circuit
   voltage, a series resistance and N_RC RC elements, all depending on the state of charge. A positive current
   charges the cell, as in the Battery Data Format. Within a step the input is constant, and each RC element is
   advanced with the exact solution for constant parameters over at most one second, or 0.05 s when a power is given.
   Plain C99 without dependencies. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "model_data.h" /* defines N_RC, the tables and MODEL_GUID */

#include "fmi2Functions.h"

#define MAX_SUBSTEP 1.0
#define MAX_SUBSTEP_POWER 0.05 /* at a given power the current changes within a step */

/* Value references, in the order of modelDescription.xml. R and tau of element k follow at VR_RC + 2 k. */
enum {
    VR_CURRENT_IN, VR_POWER_IN, VR_POWER_SWITCH, VR_START_SOC,
    VR_VOLTAGE, VR_CURRENT, VR_POWER, VR_SOC, VR_OCV, VR_R0, VR_WITHIN_LIMITS, VR_RC
};

typedef struct {
    double current_in, power_in_kw, power_switch, start_soc_pc; /* inputs and the parameter */
    double soc, u[N_RC];                                        /* states */
    double current, voltage, time;                              /* results of the last step */
    int initialised;
} State;

typedef struct {
    State s;
    fmi2CallbackLogger log;
    fmi2ComponentEnvironment environment;
    char name[128];
} Cell;

/* Linear between the points, constant outside them. */
static double lookup(const Table *t, double x) {
    int low = 0, high = t->n - 1;
    if (x <= t->x[0] || t->n == 1) return t->y[0];
    if (x >= t->x[high]) return t->y[high];
    while (high - low > 1) {
        int mid = (low + high) / 2;
        if (t->x[mid] <= x) low = mid; else high = mid;
    }
    return t->y[low] + (t->y[high] - t->y[low]) * (x - t->x[low]) / (t->x[high] - t->x[low]);
}

static void message(Cell *c, fmi2Status status, const char *text) {
    if (c->log) c->log(c->environment, c->name, status, status == fmi2Warning ? "logStatusWarning" : "logStatusError", "%s", text);
}

static double inner_voltage(const State *s) {
    double v = lookup(&OCV, s->soc);
    int k;
    for (k = 0; k < N_RC; k++) v += s->u[k];
    return v;
}

/* The current of the input. A power gives the current at which V * I equals it, or the largest power there is. */
static double input_current(const State *s, int *reachable) {
    double e, r, root;
    *reachable = 1;
    if (s->power_switch < 0.5) return s->current_in;
    e = inner_voltage(s);
    r = lookup(&R0, s->soc);
    root = e * e + 4.0 * r * 1000.0 * s->power_in_kw;
    if (root < 0.0) { *reachable = 0; root = 0.0; }
    return (sqrt(root) - e) / (2.0 * r);
}

static int results(State *s) {
    int reachable;
    s->current = input_current(s, &reachable);
    s->voltage = inner_voltage(s) + s->current * lookup(&R0, s->soc);
    return reachable;
}

static void start(State *s) {
    memset(s->u, 0, sizeof s->u);
    s->soc = s->start_soc_pc / 100.0;
    results(s);
}

static int advance(State *s, double h) {
    int steps = (int)ceil(h / (s->power_switch < 0.5 ? MAX_SUBSTEP : MAX_SUBSTEP_POWER) - 1e-9), all = 1, n, k;
    double dt;
    if (steps < 1) steps = 1;
    dt = h / steps;
    for (n = 0; n < steps; n++) {
        int reachable;
        double i = input_current(s, &reachable), next = s->soc + i * dt / 3600.0 / CAPACITY_AH, mid = 0.5 * (s->soc + next);
        all = all && reachable;
        for (k = 0; k < N_RC; k++) {
            double r = lookup(&R[k], mid), decay = exp(-dt / (r * lookup(&C[k], mid)));
            s->u[k] = s->u[k] * decay + r * i * (1.0 - decay);
        }
        s->soc = next;
    }
    s->time += h;
    return results(s) && all;
}

static double *variable(State *s, fmi2ValueReference vr) {
    switch (vr) {
        case VR_CURRENT_IN: return &s->current_in;
        case VR_POWER_IN: return &s->power_in_kw;
        case VR_POWER_SWITCH: return &s->power_switch;
        case VR_START_SOC: return &s->start_soc_pc;
        default: return NULL;
    }
}

/* -- FMI 2.0 ---------------------------------------------------------------------------------------------- */

FMI2_Export const char *fmi2GetTypesPlatform(void) { return fmi2TypesPlatform; }
FMI2_Export const char *fmi2GetVersion(void) { return fmi2Version; }

FMI2_Export fmi2Component fmi2Instantiate(fmi2String name, fmi2Type type, fmi2String guid, fmi2String resources,
                                          const fmi2CallbackFunctions *functions, fmi2Boolean visible, fmi2Boolean logging) {
    Cell *c;
    (void)resources; (void)visible; (void)logging;
    if (type != fmi2CoSimulation || !guid || strcmp(guid, MODEL_GUID) != 0) return NULL;
    c = calloc(1, sizeof *c);
    if (!c) return NULL;
    if (functions) { c->log = functions->logger; c->environment = functions->componentEnvironment; }
    snprintf(c->name, sizeof c->name, "%s", name ? name : "cell");
    c->s.start_soc_pc = START_SOC_PC;
    start(&c->s);
    return c;
}

FMI2_Export void fmi2FreeInstance(fmi2Component c) { free(c); }
FMI2_Export fmi2Status fmi2SetDebugLogging(fmi2Component c, fmi2Boolean on, size_t n, const fmi2String names[]) {
    (void)c; (void)on; (void)n; (void)names; return fmi2OK;
}
FMI2_Export fmi2Status fmi2SetupExperiment(fmi2Component c, fmi2Boolean tolerance_defined, fmi2Real tolerance, fmi2Real start_time,
                                           fmi2Boolean stop_defined, fmi2Real stop) {
    (void)tolerance_defined; (void)tolerance; (void)stop_defined; (void)stop;
    ((Cell *)c)->s.time = start_time;
    return fmi2OK;
}
FMI2_Export fmi2Status fmi2EnterInitializationMode(fmi2Component c) { (void)c; return fmi2OK; }

FMI2_Export fmi2Status fmi2ExitInitializationMode(fmi2Component component) {
    Cell *c = component;
    if (!(c->s.start_soc_pc >= 0.0 && c->s.start_soc_pc <= 100.0)) {
        message(c, fmi2Error, "SET_START_SOC_pc must lie between 0 and 100");
        return fmi2Error;
    }
    start(&c->s);
    c->s.initialised = 1;
    return fmi2OK;
}
FMI2_Export fmi2Status fmi2Terminate(fmi2Component c) { (void)c; return fmi2OK; }

FMI2_Export fmi2Status fmi2Reset(fmi2Component component) {
    Cell *c = component;
    memset(&c->s, 0, sizeof c->s);
    c->s.start_soc_pc = START_SOC_PC;
    start(&c->s);
    return fmi2OK;
}

FMI2_Export fmi2Status fmi2GetReal(fmi2Component component, const fmi2ValueReference vr[], size_t n, fmi2Real value[]) {
    Cell *c = component;
    State *s = &c->s;
    size_t i;
    if (!s->initialised) start(s); /* outputs follow the start value during initialisation */
    for (i = 0; i < n; i++) {
        const double *own = variable(s, vr[i]);
        if (own) { value[i] = *own; continue; }
        switch (vr[i]) {
            case VR_VOLTAGE: value[i] = s->voltage; break;
            case VR_CURRENT: value[i] = s->current; break;
            case VR_POWER: value[i] = s->voltage * s->current; break;
            case VR_SOC: value[i] = 100.0 * s->soc; break;
            case VR_OCV: value[i] = lookup(&OCV, s->soc); break;
            case VR_R0: value[i] = lookup(&R0, s->soc); break;
            case VR_WITHIN_LIMITS:
                value[i] = s->voltage >= LOWER_VOLTAGE - 1e-3 && s->voltage <= UPPER_VOLTAGE + 1e-3 && s->soc >= -1e-6 && s->soc <= 1.0 + 1e-6;
                break;
            default: {
                int k = ((int)vr[i] - VR_RC) / 2;
                double r;
                if (k < 0 || k >= N_RC) { message(c, fmi2Error, "unknown value reference"); return fmi2Error; }
                r = lookup(&R[k], s->soc);
                value[i] = ((int)vr[i] - VR_RC) % 2 ? r * lookup(&C[k], s->soc) : r;
            }
        }
    }
    return fmi2OK;
}

FMI2_Export fmi2Status fmi2SetReal(fmi2Component component, const fmi2ValueReference vr[], size_t n, const fmi2Real value[]) {
    Cell *c = component;
    size_t i;
    for (i = 0; i < n; i++) {
        double *own = variable(&c->s, vr[i]);
        if (!own) { message(c, fmi2Error, "this variable cannot be set"); return fmi2Error; }
        if (vr[i] == VR_START_SOC && c->s.initialised) {
            message(c, fmi2Error, "SET_START_SOC_pc can only be set before the simulation starts");
            return fmi2Error;
        }
        if (!isfinite(value[i])) { message(c, fmi2Error, "an input is not a number"); return fmi2Error; }
        *own = value[i];
    }
    return fmi2OK;
}

FMI2_Export fmi2Status fmi2DoStep(fmi2Component component, fmi2Real time, fmi2Real h, fmi2Boolean keep) {
    Cell *c = component;
    (void)time; (void)keep;
    if (!(h >= 0.0 && h <= 1e7)) { message(c, fmi2Error, "the step size must lie between 0 and 1e7 s"); return fmi2Error; }
    if (h > 0.0 && !advance(&c->s, h)) {
        message(c, fmi2Warning, "the cell cannot deliver this power; its largest power was used");
        return fmi2Warning;
    }
    return fmi2OK;
}

/* The state is plain data, so saving and restoring it is a copy. */
FMI2_Export fmi2Status fmi2GetFMUstate(fmi2Component c, fmi2FMUstate *state) {
    if (!*state && !(*state = malloc(sizeof(State)))) return fmi2Error;
    memcpy(*state, &((Cell *)c)->s, sizeof(State));
    return fmi2OK;
}
FMI2_Export fmi2Status fmi2SetFMUstate(fmi2Component c, fmi2FMUstate state) { memcpy(&((Cell *)c)->s, state, sizeof(State)); return fmi2OK; }
FMI2_Export fmi2Status fmi2FreeFMUstate(fmi2Component c, fmi2FMUstate *state) { (void)c; free(*state); *state = NULL; return fmi2OK; }

FMI2_Export fmi2Status fmi2GetStatus(fmi2Component c, const fmi2StatusKind k, fmi2Status *v) { (void)c; (void)k; (void)v; return fmi2Discard; }
FMI2_Export fmi2Status fmi2GetRealStatus(fmi2Component c, const fmi2StatusKind k, fmi2Real *v) {
    if (k == fmi2LastSuccessfulTime) { *v = ((Cell *)c)->s.time; return fmi2OK; }
    return fmi2Discard;
}
FMI2_Export fmi2Status fmi2GetIntegerStatus(fmi2Component c, const fmi2StatusKind k, fmi2Integer *v) { (void)c; (void)k; (void)v; return fmi2Discard; }
FMI2_Export fmi2Status fmi2GetBooleanStatus(fmi2Component c, const fmi2StatusKind k, fmi2Boolean *v) { (void)c; (void)k; *v = fmi2False; return fmi2OK; }
FMI2_Export fmi2Status fmi2GetStringStatus(fmi2Component c, const fmi2StatusKind k, fmi2String *v) { (void)c; (void)k; (void)v; return fmi2Discard; }

/* Not used by this model, but every FMU has to have them. */
#define NONE_OF(kind, type) \
    FMI2_Export fmi2Status fmi2Get##kind(fmi2Component c, const fmi2ValueReference vr[], size_t n, type v[]) { (void)c; (void)vr; (void)v; return n ? fmi2Error : fmi2OK; } \
    FMI2_Export fmi2Status fmi2Set##kind(fmi2Component c, const fmi2ValueReference vr[], size_t n, const type v[]) { (void)c; (void)vr; (void)v; return n ? fmi2Error : fmi2OK; }
NONE_OF(Integer, fmi2Integer)
NONE_OF(Boolean, fmi2Boolean)
NONE_OF(String, fmi2String)
FMI2_Export fmi2Status fmi2SerializedFMUstateSize(fmi2Component c, fmi2FMUstate s, size_t *n) { (void)c; (void)s; (void)n; return fmi2Error; }
FMI2_Export fmi2Status fmi2SerializeFMUstate(fmi2Component c, fmi2FMUstate s, fmi2Byte b[], size_t n) { (void)c; (void)s; (void)b; (void)n; return fmi2Error; }
FMI2_Export fmi2Status fmi2DeSerializeFMUstate(fmi2Component c, const fmi2Byte b[], size_t n, fmi2FMUstate *s) { (void)c; (void)b; (void)n; (void)s; return fmi2Error; }
FMI2_Export fmi2Status fmi2GetDirectionalDerivative(fmi2Component c, const fmi2ValueReference u[], size_t nu, const fmi2ValueReference k[], size_t nk, const fmi2Real du[], fmi2Real dz[]) {
    (void)c; (void)u; (void)nu; (void)k; (void)nk; (void)du; (void)dz; return fmi2Error;
}
FMI2_Export fmi2Status fmi2SetRealInputDerivatives(fmi2Component c, const fmi2ValueReference vr[], size_t n, const fmi2Integer o[], const fmi2Real v[]) { (void)c; (void)vr; (void)o; (void)v; return n ? fmi2Error : fmi2OK; }
FMI2_Export fmi2Status fmi2GetRealOutputDerivatives(fmi2Component c, const fmi2ValueReference vr[], size_t n, const fmi2Integer o[], fmi2Real v[]) { (void)c; (void)vr; (void)o; (void)v; return n ? fmi2Error : fmi2OK; }
FMI2_Export fmi2Status fmi2CancelStep(fmi2Component c) { (void)c; return fmi2Error; }
