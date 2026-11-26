#!/usr/bin/env python3
"""
Husky LED Control — Native Linux GTK4/Libadwaita controller for
Husky Gaming keyboards using SONiX/EVision VID 0x320F PID 0x5016 (TK50S / WsKeyboardV102).
Protocol reverse-engineered directly from the official Central de Controle Husky (DeviceBase.dll).
"""

import argparse
import glob
import os
import select
import sys

VID = "0000320F"
PID = "00005016"
REPORT_SIZE = 64
REPORT_ID = 0x04

# Exact hardware effect IDs from WsUsbHidDevice.SetLedEffectV102 / GetLedEffectV102
EFFECTS = [
    (0x05, "Cor Fixa (Estático)"),
    (0x00, "Onda (Wave)"),
    (0x0C, "Arco-íris (Rainbow)"),
    (0x04, "Respiração (Breathing)"),
    (0x03, "Neon (Espectro)"),
    (0x06, "Reativo ao Toque"),
    (0x08, "Linha Reativa"),
    (0x10, "Apagar ao Teclar"),
    (0x07, "Gotas de Chuva"),
    (0x0E, "Chuva (Rain Scene)"),
    (0x09, "Estrelado (Starlit)"),
    (0x02, "Difusão (Diffusion)"),
    (0x0B, "Cachoeira (Waterfall)"),
    (0x0F, "Varredura (Scanning)"),
    (0x01, "Persiana (Window Shades)"),
    (0x0A, "Flores (Flowers Bloom)"),
    (0x0D, "Rotativo (Cartoon)"),
    (0x11, "Fluxo (Fluxay)"),
    (0x13, "Desligado (Off)"),
]

PRESET_COLORS = [
    ("Vermelho", (255, 0, 0)),
    ("Laranja", (255, 90, 0)),
    ("Amarelo", (255, 220, 0)),
    ("Verde", (0, 255, 60)),
    ("Ciano", (0, 230, 255)),
    ("Azul", (0, 80, 255)),
    ("Roxo", (160, 0, 255)),
    ("Rosa", (255, 0, 140)),
    ("Branco", (255, 255, 255)),
]

UDEV_CMD = (
    'echo \'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="320f", ATTRS{idProduct}=="5016", TAG+="uaccess"\' '
    '| sudo tee /etc/udev/rules.d/70-husky-keyboard.rules '
    '&& sudo udevadm control --reload-rules && sudo udevadm trigger'
)


def find_husky_hidraw() -> tuple[str | None, bool]:
    """Return (device_path, is_writable) for the 0xFF1C vendor interface of 320F:5016."""
    candidates = []
    for sys_path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent_path = os.path.join(sys_path, "device", "uevent")
        if not os.path.exists(uevent_path):
            continue
        with open(uevent_path, "r", errors="ignore") as f:
            txt = f.read()
        if f"HID_ID=0003:{VID}:{PID}" not in txt:
            continue
        dev_path = "/dev/" + os.path.basename(sys_path)
        # Prefer the vendor HID interface (input1 / Usage Page 0xFF1C / Report ID 0x04)
        desc_path = os.path.join(sys_path, "device", "report_descriptor")
        is_vendor = False
        try:
            desc = open(desc_path, "rb").read()
            if b"\x06\x1c\xff" in desc and b"\x85\x04" in desc:
                is_vendor = True
        except Exception:
            pass
        candidates.append((0 if is_vendor else 1, dev_path))

    if not candidates:
        return None, False
    candidates.sort()
    dev = candidates[0][1]
    writable = os.access(dev, os.R_OK | os.W_OK)
    return dev, writable


def _set_address(buf: bytearray, profile_idx: int) -> None:
    addr = 0x40 * profile_idx
    buf[5] = addr & 0xFF
    buf[6] = (addr >> 8) & 0xFF


def _set_cs(buf: bytearray) -> None:
    cs = sum(buf[3:])
    buf[1] = cs & 0xFF
    buf[2] = (cs >> 8) & 0xFF


def build_set_led_packet(
    effect_id: int,
    brightness: int,
    speed: int,
    direction: int,
    multicolor: bool,
    rgb: tuple[int, int, int],
    profile: int = 1,
) -> bytes:
    profile_idx = max(0, profile - 1) & 0xFF
    buf = bytearray(REPORT_SIZE)
    buf[0] = REPORT_ID
    buf[3] = 0x06  # SetLedEffectV102
    buf[4] = 0x38
    _set_address(buf, profile_idx)
    buf[7] = 0x55
    buf[8] = profile_idx
    buf[9] = effect_id & 0xFF
    buf[10] = max(0, min(4, int(brightness)))
    buf[11] = (4 - int(speed)) if int(speed) <= 4 else 0
    buf[12] = int(direction) & 0x0F
    buf[13] = 1 if multicolor else 0
    buf[14] = max(0, min(255, int(rgb[0])))
    buf[15] = max(0, min(255, int(rgb[1])))
    buf[16] = max(0, min(255, int(rgb[2])))
    _set_cs(buf)
    return bytes(buf)


def build_get_led_packet(profile: int = 1) -> bytes:
    profile_idx = max(0, profile - 1) & 0xFF
    buf = bytearray(REPORT_SIZE)
    buf[0] = REPORT_ID
    buf[3] = 0x05  # GetLedEffectV102
    buf[4] = 0x38
    _set_address(buf, profile_idx)
    buf[8] = profile_idx
    _set_cs(buf)
    return bytes(buf)


def send_hid_packet(dev_path: str, packet: bytes, expect_reply: bool = True) -> bytes | None:
    fd = os.open(dev_path, os.O_RDWR | os.O_NONBLOCK)
    try:
        # Drain any stale input reports
        while True:
            r, _, _ = select.select([fd], [], [], 0.01)
            if not r:
                break
            try:
                os.read(fd, 128)
            except BlockingIOError:
                break

        os.write(fd, packet)
        if not expect_reply:
            return None

        r, _, _ = select.select([fd], [], [], 0.5)
        if r:
            return os.read(fd, 128)
        return None
    finally:
        os.close(fd)


def read_led_state(dev_path: str, profile: int = 1) -> dict | None:
    pkt = build_get_led_packet(profile=profile)
    reply = send_hid_packet(dev_path, pkt, expect_reply=True)
    if not reply or len(reply) < 17:
        return None
    # Note: hidraw read includes report ID at byte 0 if multiple report IDs exist
    offset = 0 if reply[0] == REPORT_ID else -1
    if offset == -1:
        reply = bytes([REPORT_ID]) + reply
    hw_effect = reply[9]
    brightness = min(4, reply[10])
    raw_speed = reply[11]
    speed = (4 - raw_speed) if raw_speed < 4 else 0
    direction = reply[12] & 0x0F
    multicolor = reply[13] > 0
    rgb = (reply[14], reply[15], reply[16])
    return {
        "effect_id": hw_effect,
        "brightness": brightness,
        "speed": speed,
        "direction": direction,
        "multicolor": multicolor,
        "rgb": rgb,
    }


def run_gui() -> None:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gtk

    class HuskyLedWindow(Adw.ApplicationWindow):
        def __init__(self, app: Adw.Application) -> None:
            super().__init__(application=app, title="Husky LED Control (Linux)")
            self.set_default_size(520, 620)
            self.current_rgb = (0, 230, 255)
            self._loading = False

            toolbar_view = Adw.ToolbarView()
            header = Adw.HeaderBar()

            btn_read = Gtk.Button(label="Ler do Teclado")
            btn_read.connect("clicked", lambda *_: self.sync_from_keyboard())
            header.pack_start(btn_read)

            btn_off = Gtk.Button(label="Desligar LED")
            btn_off.add_css_class("destructive-action")
            btn_off.connect("clicked", lambda *_: self.turn_off())
            header.pack_end(btn_off)

            toolbar_view.add_top_bar(header)

            scroll = Gtk.ScrolledWindow()
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            content.set_margin_top(16)
            content.set_margin_bottom(16)
            content.set_margin_start(18)
            content.set_margin_end(18)

            # Device status banner
            status_group = Adw.PreferencesGroup()
            self.status_row = Adw.ActionRow(title="Teclado Husky (320F:5016)", subtitle="Procurando...")
            self.status_badge = Gtk.Label(label="...")
            self.status_badge.add_css_class("heading")
            self.status_row.add_suffix(self.status_badge)
            status_group.add(self.status_row)
            content.append(status_group)

            # Permission warning box (hidden when writable)
            self.perm_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            self.perm_label = Gtk.Label(
                label="Sem permissão no /dev/hidraw. Rode este comando 1 vez no terminal para liberar:",
                wrap=True,
                xalign=0,
            )
            self.perm_label.add_css_class("error")
            cmd_entry = Gtk.Entry(text=UDEV_CMD)
            cmd_entry.set_editable(False)
            btn_copy = Gtk.Button(label="Copiar comando udev")
            btn_copy.connect("clicked", self._copy_udev_cmd)
            self.perm_box.append(self.perm_label)
            self.perm_box.append(cmd_entry)
            self.perm_box.append(btn_copy)
            content.append(self.perm_box)

            # Effect & Mode controls
            fx_group = Adw.PreferencesGroup(title="Iluminação")

            self.effect_combo = Adw.ComboRow(title="Efeito")
            effect_names = Gtk.StringList.new([name for _, name in EFFECTS])
            self.effect_combo.set_model(effect_names)
            self.effect_combo.connect("notify::selected", lambda *_: self.apply_current())
            fx_group.add(self.effect_combo)

            self.multicolor_switch = Adw.SwitchRow(
                title="Modo Arco-íris / Multicolor",
                subtitle="Desligue para usar uma cor sólida escolhida abaixo",
            )
            self.multicolor_switch.connect("notify::active", lambda *_: self.apply_current())
            fx_group.add(self.multicolor_switch)

            # Color picker row
            color_row = Adw.ActionRow(title="Cor Personalizada", subtitle="Clique para escolher qualquer cor RGB")
            self.color_btn = Gtk.ColorDialogButton.new(Gtk.ColorDialog())
            rgba = Gdk.RGBA()
            rgba.parse(f"rgb({self.current_rgb[0]},{self.current_rgb[1]},{self.current_rgb[2]})")
            self.color_btn.set_rgba(rgba)
            self.color_btn.set_valign(Gtk.Align.CENTER)
            self.color_btn.connect("notify::rgba", self._on_color_picked)
            color_row.add_suffix(self.color_btn)
            fx_group.add(color_row)

            # Brightness slider (0..4)
            bright_row = Adw.ActionRow(title="Brilho", subtitle="Nível 0 (mínimo) a 4 (máximo)")
            self.bright_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 4, 1)
            self.bright_scale.set_value(4)
            self.bright_scale.set_size_request(180, -1)
            self.bright_scale.set_draw_value(True)
            self.bright_scale.set_digits(0)
            self.bright_scale.set_valign(Gtk.Align.CENTER)
            self.bright_scale.connect("value-changed", lambda *_: self.apply_current())
            bright_row.add_suffix(self.bright_scale)
            fx_group.add(bright_row)

            # Speed slider (0..4)
            speed_row = Adw.ActionRow(title="Velocidade", subtitle="Nível 0 (lento) a 4 (rápido)")
            self.speed_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 4, 1)
            self.speed_scale.set_value(2)
            self.speed_scale.set_size_request(180, -1)
            self.speed_scale.set_draw_value(True)
            self.speed_scale.set_digits(0)
            self.speed_scale.set_valign(Gtk.Align.CENTER)
            self.speed_scale.connect("value-changed", lambda *_: self.apply_current())
            speed_row.add_suffix(self.speed_scale)
            fx_group.add(speed_row)

            # Direction & Profile
            self.dir_combo = Adw.ComboRow(title="Direção")
            self.dir_combo.set_model(Gtk.StringList.new(["Esquerda / Padrão", "Direita / Inverso", "Cima", "Baixo"]))
            self.dir_combo.connect("notify::selected", lambda *_: self.apply_current())
            fx_group.add(self.dir_combo)

            self.profile_combo = Adw.ComboRow(title="Perfil do Teclado")
            self.profile_combo.set_model(Gtk.StringList.new(["Perfil 1", "Perfil 2", "Perfil 3"]))
            self.profile_combo.connect("notify::selected", lambda *_: self.sync_from_keyboard())
            fx_group.add(self.profile_combo)

            content.append(fx_group)

            # Quick Preset Color Swatches
            presets_group = Adw.PreferencesGroup(title="Cores Rápidas (Cor Fixa)")
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_max_children_per_line(5)
            flow.set_column_spacing(8)
            flow.set_row_spacing(8)
            for label, rgb in PRESET_COLORS:
                btn = Gtk.Button(label=label)
                btn.add_css_class("pill")
                btn.connect("clicked", lambda *_a, c=rgb: self.apply_preset_color(c))
                flow.append(btn)
            presets_group.add(flow)
            content.append(presets_group)

            self.feedback_label = Gtk.Label(label="", xalign=0)
            self.feedback_label.add_css_class("dim-label")
            content.append(self.feedback_label)

            scroll.set_child(content)
            toolbar_view.set_content(scroll)
            self.set_content(toolbar_view)

            self.refresh_device()
            if self.dev_path and self.writable:
                self.sync_from_keyboard()

        def _copy_udev_cmd(self, _btn) -> None:
            clipboard = self.get_clipboard()
            clipboard.set(UDEV_CMD)
            self.feedback_label.set_text("Comando copiado! Cole no terminal e reabra o app.")

        def refresh_device(self) -> None:
            self.dev_path, self.writable = find_husky_hidraw()
            if not self.dev_path:
                self.status_badge.set_text("○ Não encontrado")
                self.status_row.set_subtitle("Conecte o teclado Husky (320F:5016)")
                self.perm_box.set_visible(False)
            elif not self.writable:
                self.status_badge.set_text("⚠ Sem permissão")
                self.status_row.set_subtitle(f"Encontrado em {self.dev_path} (requer regra udev)")
                self.perm_box.set_visible(True)
            else:
                self.status_badge.set_text("● Conectado")
                self.status_badge.add_css_class("success")
                self.status_row.set_subtitle(f"Pronto em {self.dev_path}")
                self.perm_box.set_visible(False)

        def _on_color_picked(self, btn: Gtk.ColorDialogButton, _param) -> None:
            rgba = btn.get_rgba()
            self.current_rgb = (
                int(round(rgba.red * 255)),
                int(round(rgba.green * 255)),
                int(round(rgba.blue * 255)),
            )
            if not self._loading:
                self._loading = True
                self.multicolor_switch.set_active(False)
                self._loading = False
                self.apply_current()

        def apply_preset_color(self, rgb: tuple[int, int, int]) -> None:
            self._loading = True
            self.current_rgb = rgb
            rgba = Gdk.RGBA()
            rgba.parse(f"rgb({rgb[0]},{rgb[1]},{rgb[2]})")
            self.color_btn.set_rgba(rgba)
            self.effect_combo.set_selected(0)  # Cor Fixa (0x05)
            self.multicolor_switch.set_active(False)
            self._loading = False
            self.apply_current()

        def turn_off(self) -> None:
            self._loading = True
            self.effect_combo.set_selected(len(EFFECTS) - 1)  # 0x13 Off
            self._loading = False
            self.apply_current()

        def sync_from_keyboard(self) -> None:
            self.refresh_device()
            if not self.dev_path or not self.writable:
                return
            profile = self.profile_combo.get_selected() + 1
            try:
                state = read_led_state(self.dev_path, profile=profile)
                if not state:
                    self.feedback_label.set_text("Teclado não respondeu à leitura (mas envio funciona).")
                    return
                self._loading = True
                for idx, (eid, _) in enumerate(EFFECTS):
                    if eid == state["effect_id"]:
                        self.effect_combo.set_selected(idx)
                        break
                self.bright_scale.set_value(state["brightness"])
                self.speed_scale.set_value(state["speed"])
                self.dir_combo.set_selected(min(3, state["direction"]))
                self.multicolor_switch.set_active(state["multicolor"])
                self.current_rgb = state["rgb"]
                rgba = Gdk.RGBA()
                rgba.parse(f"rgb({self.current_rgb[0]},{self.current_rgb[1]},{self.current_rgb[2]})")
                self.color_btn.set_rgba(rgba)
                self._loading = False
                self.feedback_label.set_text(f"Sincronizado com Perfil {profile} do teclado.")
            except Exception as exc:
                self._loading = False
                self.feedback_label.set_text(f"Erro ao ler: {exc}")

        def apply_current(self) -> None:
            if self._loading:
                return
            self.refresh_device()
            if not self.dev_path or not self.writable:
                return
            effect_id, effect_name = EFFECTS[self.effect_combo.get_selected()]
            brightness = int(round(self.bright_scale.get_value()))
            speed = int(round(self.speed_scale.get_value()))
            direction = self.dir_combo.get_selected()
            multicolor = self.multicolor_switch.get_active()
            profile = self.profile_combo.get_selected() + 1

            pkt = build_set_led_packet(
                effect_id=effect_id,
                brightness=brightness,
                speed=speed,
                direction=direction,
                multicolor=multicolor,
                rgb=self.current_rgb,
                profile=profile,
            )
            try:
                send_hid_packet(self.dev_path, pkt, expect_reply=True)
                self.feedback_label.set_text(
                    f"Aplicado: {effect_name} | Brilho {brightness}/4 | RGB {self.current_rgb}"
                )
            except Exception as exc:
                self.feedback_label.set_text(f"Erro ao enviar: {exc}")

    class HuskyApp(Adw.Application):
        def __init__(self) -> None:
            super().__init__(application_id="dev.fox.HuskyLedControl")

        def do_activate(self) -> None:
            win = self.props.active_window
            if not win:
                win = HuskyLedWindow(self)
            win.present()

    HuskyApp().run(None)


def main() -> None:
    parser = argparse.ArgumentParser(description="Husky LED Control (320F:5016)")
    parser.add_argument("--color", help="Hex RGB color (e.g. ff0000) for static mode")
    parser.add_argument("--effect", type=lambda x: int(x, 0), help="Hardware effect ID (e.g. 0x05 static, 0x00 wave, 0x13 off)")
    parser.add_argument("--brightness", type=int, default=4, help="Brightness 0..4")
    parser.add_argument("--speed", type=int, default=2, help="Speed 0..4")
    parser.add_argument("--rainbow", action="store_true", help="Enable multicolor/rainbow")
    parser.add_argument("--off", action="store_true", help="Turn LEDs off")
    parser.add_argument("--profile", type=int, default=1, help="Profile 1..3")
    args = parser.parse_args()

    if args.color or args.effect is not None or args.off:
        dev, writable = find_husky_hidraw()
        if not dev:
            print("Erro: Teclado Husky (320F:5016) não encontrado.", file=sys.stderr)
            sys.exit(1)
        if not writable:
            print(f"Erro: Sem permissão em {dev}. Rode:\n{UDEV_CMD}", file=sys.stderr)
            sys.exit(1)
        rgb = (255, 255, 255)
        if args.color:
            h = args.color.lstrip("#")
            rgb = (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        eid = 0x13 if args.off else (args.effect if args.effect is not None else 0x05)
        pkt = build_set_led_packet(eid, args.brightness, args.speed, 0, args.rainbow, rgb, args.profile)
        send_hid_packet(dev, pkt, expect_reply=True)
        print(f"OK: enviado para {dev} (efeito=0x{eid:02X}, brilho={args.brightness}, rgb={rgb})")
    else:
        run_gui()


if __name__ == "__main__":
    main()
