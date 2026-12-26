"""ESP32-C6 NNC6521 manual validation GUI."""
import argparse
import tkinter as tk
from manual_ui import ManualConsole
from manual_model import REGISTERS,RECIPES,parse_script
from protocol import preset

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--smoke-test',action='store_true');args=parser.parse_args()
    root=tk.Tk()
    if args.smoke_test:root.withdraw()
    app=ManualConsole(root)
    if args.smoke_test:
        from wave_editor import WaveEditor
        from wave_features import WaveFeatures,NAMES
        for panel in app.waves:
            for name in ('双相脉冲','正弦','三角','非对称','AM 包络'):panel.set(*preset(name))
            panel.set(*preset('三角'))
            editor=WaveEditor(panel)
            editor.count.set('128');editor.resize_data();editor.peak.set('40');editor.generate();editor.undo();editor.apply()
            for name in NAMES:
                panel.preset.set(name);features=WaveFeatures(panel);features.calculate();features.apply()
        for i in range(len(REGISTERS)):app.regtree.selection_set(str(i));app.select_register()
        for script in RECIPES.values():parse_script(script)
        root.update_idletasks();root.destroy();print(f'PASS: GUI, {len(REGISTERS)} register editors, graphical editor, all five physical waveform templates and scripts; no serial port opened')
    else:root.mainloop()

if __name__=='__main__':main()
