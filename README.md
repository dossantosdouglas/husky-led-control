# Husky LED Control (Linux)

Controlador nativo em **GTK4 / Libadwaita** (e CLI) para teclados mecânicos **Husky Gaming** com chip **SONiX / EVision (`320F:5016` — modelo `TK50S` / `WsKeyboardV102`)** no Linux.

Protocolo USB HID (`Report ID 0x04`, 64 bytes, `Usage Page 0xFF1C`) mapeado a partir do software oficial *Central de Controle Husky*.

## Recursos
- Interface gráfica nativa **GTK4 + Libadwaita** (GNOME / Wayland)
- Todos os **19 efeitos oficiais** do firmware (Cor Fixa, Onda, Arco-íris, Respiração, Neon, Reativo ao Toque, Linha Reativa, Gotas de Chuva, Estrelado, Cachoeira, Varredura, Desligado, etc.)
- Seletor de cor RGB completo, 9 cores rápidas e modo **Arco-íris / Multicolor**
- Controle de **Brilho (0–4)**, **Velocidade (0–4)**, **Direção**, **Perfis 1–3** e leitura do estado atual do teclado
- Modo **CLI** para automação e scripts

## Instalação

```bash
git clone https://github.com/dossantosdouglas/husky-led-control.git
cd husky-led-control
chmod +x install.sh
./install.sh
```

### Regra udev (permissão USB sem `sudo`)
O `install.sh` já instala automaticamente, ou rode manualmente:
```bash
echo 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="320f", ATTRS{idProduct}=="5016", TAG+="uaccess"' \
  | sudo tee /etc/udev/rules.d/70-husky-keyboard.rules \
  && sudo udevadm control --reload-rules && sudo udevadm trigger
```

## Uso via Terminal (CLI)
```bash
# Abrir interface gráfica
husky-led-control.py

# Cor fixa (ex: ciano brilho máximo)
husky-led-control.py --color 00e6ff --brightness 4

# Efeito Onda arco-íris
husky-led-control.py --effect 0x00 --rainbow --speed 3 --brightness 4

# Desligar LEDs
husky-led-control.py --off
```
