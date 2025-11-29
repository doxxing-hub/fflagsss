import dearpygui.dearpygui as dpg
import requests
import re
import ctypes
from ctypes import sizeof, byref, c_void_p, c_size_t
import pymem
import json
import threading
import time
import os
from pathlib import Path

os.system("title FFlag Console")
print("[+] Loading")
print("[+] Trying To Find Roblox!")

APP_DIR = Path(os.path.expanduser("~")) / ".FFlagManager"
APP_DIR.mkdir(parents=True, exist_ok=True)
USER_FLAGS_FILE = APP_DIR / "user_flags.json"

DEFAULT_FLAGS = []

if not USER_FLAGS_FILE.exists():
    USER_FLAGS_FILE.write_text(json.dumps(DEFAULT_FLAGS, indent=4))

user_flags = []
all_preset_flags = []
selected_preset_flag = None
selected_modified_flag = None
roblox_status = "not_running"
pm = None
base_address = None
all_offsets = {}
search_preset_term = ""
search_modified_term = ""

alrprinted = False

def find_roblox_process():
    global alrprinted
    try:
        for p in pymem.process.list_processes():
            if p.th32ProcessID and "RobloxPlayerBeta.exe" in p.szExeFile.decode('utf-8', 'ignore'):
                if not alrprinted:
                    print("[+] Found Roblox!")
                    alrprinted = True
                return p.th32ProcessID
        
        if alrprinted:
            print("[-] Roblox Not Found")
            alrprinted = False
        
    except Exception:
        pass
    return None

def get_module_base(pid):
    kernel32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi
    hProcess = kernel32.OpenProcess(0x0410, False, pid)
    if not hProcess:
        return None
    try:
        hModules = (c_void_p * 1)()
        cbNeeded = c_size_t()
        if psapi.EnumProcessModules(hProcess, byref(hModules), sizeof(hModules), byref(cbNeeded)):
            return int(hModules[0])
    finally:
        kernel32.CloseHandle(hProcess)
    return None

def fetch_fflag_offsets():
    url = "https://raw.githubusercontent.com/doxxing-hub/fastflags/refs/heads/main/FFlags.hpp"
    try:
        text = requests.get(url, timeout=20).text
        namespace = re.search(r'namespace FFlags\s*\{([^}]+)\}', text, re.DOTALL)
        if not namespace:
            raise ValueError("FFlags namespace not found")
        matches = re.findall(r'uintptr_t\s+(\w+)\s*=\s*(0x[0-9A-Fa-f]+);', namespace.group(1))
        return {name: int(offset, 16) for name, offset in matches}
    except Exception as e:
        print(f"Failed to fetch FFlags: {e}")
        return None

def monitor_roblox():
    global roblox_status, pm, base_address
    while True:
        pid = find_roblox_process()
        if pid:
            if not pm:
                try:
                    pm = pymem.Pymem(pid)
                except:
                    pm = None
            base_address = get_module_base(pid)
            if base_address:
                roblox_status = 'attached'
            else:
                pm = None
                roblox_status = 'running'
        else:
            pm = None
            base_address = None
            roblox_status = 'not_running'
        time.sleep(2)

def cache_offsets():
    global all_offsets, all_preset_flags
    offsets = fetch_fflag_offsets()
    if offsets:
        all_offsets = offsets
        all_preset_flags = sorted(list(offsets.keys()))
        print(f"[+] Loaded {len(all_preset_flags)} preset flags")
        refresh_preset_list()

def load_user_flags():
    try:
        with open(USER_FLAGS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if not isinstance(data, list):
                return DEFAULT_FLAGS
            valid_flags = []
            for f in data:
                if isinstance(f, dict) and 'name' in f and 'value' in f:
                    flag = {
                        'name': f['name'],
                        'value': f['value'],
                        'type': f.get('type', 'string')
                    }
                    valid_flags.append(flag)
            return valid_flags or DEFAULT_FLAGS
    except Exception:
        return DEFAULT_FLAGS

def save_user_flags():
    try:
        with open(USER_FLAGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(user_flags, f, indent=4)
        print(f"[+] Saved {len(user_flags)} flags")
    except Exception as e:
        print(f"[-] Save failed: {str(e)}")

def infer_type(value):
    lower_value = str(value).lower().strip()
    if lower_value in ['true', 'false']:
        return 'bool'
    try:
        if '.' in lower_value:
            float(lower_value)
            return 'float'
        int(lower_value)
        return 'int'
    except:
        pass
    return 'string'

def apply_flags_to_roblox():
    global pm, base_address, all_offsets
    
    if not pm or not base_address:
        print("[-] Roblox not attached")
        return
    
    if not all_offsets:
        print("[-] FFlag offsets not loaded yet")
        return
    
    success = fail = 0
    
    for flag in user_flags:
        flag_name = flag['name']
        value = str(flag['value']).strip()
        flag_type = flag.get('type', 'string').lower()
        
        if flag_name not in all_offsets:
            fail += 1
            continue
        
        addr = base_address + all_offsets[flag_name]
        
        try:
            if flag_type == "bool":
                pm.write_bool(addr, value.lower() == "true")
            elif flag_type == "int":
                pm.write_int(addr, int(value))
            elif flag_type == "float":
                pm.write_double(addr, float(value))
            else:
                pm.write_string(addr, value)
            success += 1
        except Exception as e:
            fail += 1
    
    print(f"[+] Applied {success} flags, {fail} failed")

def refresh_preset_list():
    if not dpg.does_item_exist("preset_list"):
        return
    
    dpg.delete_item("preset_list", children_only=True)
    
    filtered = [f for f in all_preset_flags if search_preset_term.lower() in f.lower()]
    
    if not filtered:
        dpg.add_text("No flags found", parent="preset_list")
        return
    
    for flag_name in filtered:
        is_present = any(f['name'] == flag_name for f in user_flags)
        
        def make_select_callback(name):
            return lambda s, a: on_preset_select(name, a)
        
        dpg.add_selectable(label=flag_name, 
                         parent="preset_list",
                         callback=make_select_callback(flag_name),
                         enabled=not is_present)

def on_preset_select(flag_name, selected):
    global selected_preset_flag
    if selected:
        selected_preset_flag = flag_name
        dpg.set_value("selected_flag_text", f"Selected Flag: {flag_name}")
        dpg.set_value("value_input", "")
        dpg.configure_item("set_value_btn", enabled=True)

def refresh_modified_list():
    if not dpg.does_item_exist("modified_list"):
        return
    
    dpg.delete_item("modified_list", children_only=True)
    
    filtered = [f for f in user_flags if search_modified_term.lower() in f['name'].lower()]
    
    if not filtered:
        dpg.add_text("No modified flags", parent="modified_list")
        return
    
    for flag in filtered:
        flag_display = f"{flag['name']}: {flag['value']}"
        
        def make_select_callback(f):
            return lambda s, a: on_modified_select(f, a)
        
        dpg.add_selectable(label=flag_display,
                         parent="modified_list",
                         callback=make_select_callback(flag))

def on_modified_select(flag, selected):
    global selected_modified_flag
    if selected:
        selected_modified_flag = flag
        dpg.set_value("selected_modified_text", f"{flag['name']}: {flag['value']}")
        dpg.set_value("update_value_input", str(flag['value']))
        
        if 'original_value' not in flag:
            flag['original_value'] = flag['value']
        
        dpg.configure_item("update_btn", enabled=True)
        dpg.configure_item("remove_btn", enabled=True)
        dpg.configure_item("disable_btn", enabled=True)

def set_value_callback():
    global selected_preset_flag
    if not selected_preset_flag:
        return
    
    value = dpg.get_value("value_input").strip()
    if not value:
        return
    
    user_flags.append({
        'name': selected_preset_flag,
        'value': value,
        'type': infer_type(value),
        'original_value': value
    })
    
    save_user_flags()
    refresh_modified_list()
    refresh_preset_list()
    
    selected_preset_flag = None
    dpg.set_value("selected_flag_text", "Selected Flag: None")
    dpg.set_value("value_input", "")
    dpg.configure_item("set_value_btn", enabled=False)

def update_value_callback():
    global selected_modified_flag
    if not selected_modified_flag:
        print("[-] No flag selected")
        return
    
    new_value = dpg.get_value("update_value_input").strip()
    print(f"[DEBUG] Updating {selected_modified_flag['name']} to {new_value}")
    
    for flag in user_flags:
        if flag['name'] == selected_modified_flag['name']:
            flag['value'] = new_value
            flag['type'] = infer_type(new_value)
            print(f"[+] Updated {flag['name']} = {new_value}")
            break
    
    save_user_flags()
    
    apply_single_flag(selected_modified_flag['name'], new_value)
    
    selected_modified_flag['value'] = new_value
    dpg.set_value("selected_modified_text", f"{selected_modified_flag['name']}: {new_value}")
    
    refresh_modified_list()

def apply_single_flag(flag_name, value):
    global pm, base_address, all_offsets
    
    if not pm or not base_address:
        print("[-] Roblox not attached")
        return False
    
    if not all_offsets:
        print("[-] FFlag offsets not loaded yet")
        return False
    
    if flag_name not in all_offsets:
        print(f"[-] Flag {flag_name} not found in offsets")
        return False
    
    addr = base_address + all_offsets[flag_name]
    flag_type = infer_type(value)
    value = str(value).strip()
    
    try:
        if flag_type == "bool":
            pm.write_bool(addr, value.lower() == "true")
        elif flag_type == "int":
            pm.write_int(addr, int(value))
        elif flag_type == "float":
            pm.write_double(addr, float(value))
        else:
            pm.write_string(addr, value)
        print(f"[+] Applied {flag_name} = {value} to Roblox")
        return True
    except Exception as e:
        print(f"[-] Failed to apply {flag_name}: {e}")
        return False

def remove_callback():
    global selected_modified_flag
    if not selected_modified_flag:
        return
    
    flag_name = selected_modified_flag['name']
    
    for flag in user_flags:
        if flag['name'] == flag_name:
            flag['value'] = ""
            flag['type'] = "string"
            break
    
    apply_single_flag(flag_name, "")
    
    user_flags[:] = [f for f in user_flags if f['name'] != flag_name]
    
    save_user_flags()
    refresh_modified_list()
    refresh_preset_list()
    
    selected_modified_flag = None
    dpg.set_value("selected_modified_text", "None")
    dpg.set_value("update_value_input", "")
    dpg.configure_item("update_btn", enabled=False)
    dpg.configure_item("remove_btn", enabled=False)
    dpg.configure_item("disable_btn", enabled=False)

def disable_callback():
    global selected_modified_flag
    if not selected_modified_flag:
        print("[-] No flag selected")
        return
    
    flag_name = selected_modified_flag['name']
    
    for flag in user_flags:
        if flag['name'] == flag_name:
            if 'original_value' not in flag:
                flag['original_value'] = flag['value']
            
            if flag['value'] == "":
                flag['value'] = flag.get('original_value', 'False')
                print(f"[+] Enabled {flag_name} with value {flag['value']}")
                apply_single_flag(flag_name, flag['value'])
                dpg.configure_item("disable_btn", label="Disable")
            else:
                flag['value'] = ""
                print(f"[+] Disabled {flag_name}")
                apply_single_flag(flag_name, "")
                dpg.configure_item("disable_btn", label="Enable")
            
            flag['type'] = infer_type(flag['value']) if flag['value'] else "string"
            break
    
    save_user_flags()
    
    selected_modified_flag['value'] = flag['value']
    dpg.set_value("selected_modified_text", f"{selected_modified_flag['name']}: {flag['value']}")
    dpg.set_value("update_value_input", flag['value'])
    
    refresh_modified_list()

def toggle_all_callback():
    apply_flags_to_roblox()

def search_preset_callback(sender, app_data):
    global search_preset_term
    search_preset_term = app_data
    refresh_preset_list()

def search_modified_callback(sender, app_data):
    global search_modified_term
    search_modified_term = app_data
    refresh_modified_list()

dpg.create_context()

with dpg.window(tag="main_window", label="FFlag Browser"):
    with dpg.group():
        with dpg.group(horizontal=True):
            dpg.add_input_text(hint="Search...", width=300, callback=search_preset_callback)
            dpg.add_button(label="Search")
        
        with dpg.child_window(height=200, tag="preset_list"):
            dpg.add_text("Loading presets...")
    
    dpg.add_separator()
    
    with dpg.group():
        dpg.add_text("Selected Flag: None", tag="selected_flag_text")
        with dpg.group(horizontal=True):
            dpg.add_input_text(hint="Value", tag="value_input", width=200)
            dpg.add_button(label="Set Value", tag="set_value_btn", 
                         callback=set_value_callback, enabled=False)
    
    dpg.add_separator()
    
    with dpg.group():
        with dpg.group(horizontal=True):
            dpg.add_text("Modified Flags")
            dpg.add_input_text(hint="Search modified flags...", width=200, 
                             callback=search_modified_callback)
            dpg.add_button(label="Toggle All", callback=toggle_all_callback)
        
        with dpg.child_window(height=200, tag="modified_list"):
            dpg.add_text("No modified flags")
    
    dpg.add_separator()
    
    with dpg.group():
        dpg.add_text("None", tag="selected_modified_text")
        with dpg.group(horizontal=True):
            dpg.add_input_text(hint="Enter new value", tag="update_value_input", width=200)
            dpg.add_button(label="Update", tag="update_btn", 
                         callback=update_value_callback, enabled=False)
            dpg.add_button(label="Disable", tag="disable_btn",
                         callback=disable_callback, enabled=False)
            dpg.add_button(label="Remove", tag="remove_btn", 
                         callback=remove_callback, enabled=False)

dpg.create_viewport(title="FFlag Browser", width=700, height=700)
dpg.setup_dearpygui()
dpg.show_viewport()
dpg.set_primary_window("main_window", True)

user_flags = load_user_flags()
refresh_modified_list()

threading.Thread(target=monitor_roblox, daemon=True).start()
threading.Thread(target=cache_offsets, daemon=True).start()

dpg.start_dearpygui()
dpg.destroy_context()
