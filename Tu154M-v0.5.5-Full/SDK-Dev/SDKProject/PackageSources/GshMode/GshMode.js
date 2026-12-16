'use strict';

class D30KUGshMode extends BaseInstrument {
    get templateID() { return "D30KUGshMode"; }

    connectedCallback() {
        super.connectedCallback();
        this.toggle = this.getChildById("D30KUGshToggle");
        this.toggle.onclick = () => this.changeMode();
        this.pending = false;
        this.failed = false;
        this.displayState = "";
        this.refresh();
    }

    powered() {
        return SimVar.GetSimVarValue("L:T154X_sim_custom_t154_efb_enabled", "Number") > 0 &&
            SimVar.GetSimVarValue("L:T154X_sim_custom_t154_efb_power", "Number") > 0;
    }

    mode() {
        return Number(SimVar.GetSimVarValue("L:D30KU_GSH_MODE", "Number")) === 1;
    }

    refresh() {
        if (!this.toggle) return;
        const visible = this.powered();
        const active = visible && this.mode();
        const state = [visible, active, this.failed, this.pending].join("/");
        if (state === this.displayState) return;
        this.displayState = state;
        this.toggle.style.display = visible ? "block" : "none";
        this.toggle.style.backgroundColor = this.failed ? "#7a3424" : active ? "#13604d" : "#1a2228";
        this.toggle.textContent = this.failed ? "ГСШ ОШИБКА" : active ? "ГСШ ВКЛ" : "ГСШ ВЫКЛ";
        this.toggle.disabled = this.pending || !visible;
        this.toggle.setAttribute("aria-pressed", String(active));
    }

    async changeMode() {
        if (this.pending || !this.powered()) return;
        const target = !this.mode();
        this.pending = true;
        this.failed = false;
        this.refresh();
        try {
            await SimVar.SetSimVarValue("L:D30KU_GSH_MODE", "Number", Number(target));
            for (let attempt = 0; attempt < 10 && this.mode() !== target; ++attempt) {
                await new Promise(resolve => setTimeout(resolve, 50));
            }
            this.failed = this.mode() !== target;
        } catch (error) {
            this.failed = true;
        } finally {
            this.pending = false;
            this.refresh();
        }
    }

    Update() {
        super.Update();
        this.refresh();
    }
}
registerInstrument("d30ku-gsh-mode", D30KUGshMode);
