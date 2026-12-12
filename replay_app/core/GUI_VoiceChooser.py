#!/usr/bin/env python
# coding: utf-8
# 本地离线语音音源选择框体（仅保留 LocalTTS 与 Beats 节奏音）

import pandas as pd
import re
import requests
from shutil import copy
import tkinter as tk
import threading
import ttkbootstrap as ttk
from ttkbootstrap.dialogs import Messagebox, Dialog
from tkinter.filedialog import asksaveasfilename

from .TTSengines import (
    Local_TTS_engine,
    Beats_engine,
    voice_lib,
    parse_local_voice_spec,
    speechrate_to_speed,
    speed_to_speechrate,
)
from .GUI_Language import tr
from .Exceptions import WarningPrint, SynthesisError
from .ProjConfig import home_dir, preference
from .Medias import Audio
from .Utils import mod62_timestamp
from .GUI_Util import DictCombobox
from .GUI_Link import Link


class VoiceArgs(ttk.Frame):
    def __init__(self, master, screenzoom, service: str, voice: str = '', speech_rate: int = 0, pitch_rate: int = 0):
        self.sz = screenzoom
        SZ_5 = int(self.sz * 5)
        super().__init__(master, borderwidth=SZ_5)
        self.service = service
        self.voice_description = tr('(无)')
        self.TTS = Local_TTS_engine
        self.variables = {}
        self.frames = {}
        self.labels = {}
        self.inputs = {}
        self.addition = {}
        self.display_order = []

    def update_elements(self):
        SZ_5 = int(self.sz * 5)
        for keyword in self.display_order:
            self.labels[keyword].pack(fill='none', side='left', padx=SZ_5)
            self.inputs[keyword].pack(fill='x', side='left', padx=SZ_5, expand=True)
            if self.addition.get(keyword) is not None:
                self.addition[keyword].pack(fill='none', side='left', padx=SZ_5)

    def update_items(self):
        SZ_5 = int(self.sz * 5)
        for keyword in self.display_order:
            if keyword in self.frames:
                self.frames[keyword].pack(fill='x', side='top', pady=SZ_5)

    def get_scale_to_intvar(self, variable):
        variable.set(int(variable.get()))

    def get_args(self) -> dict:
        return {
            'voice': self.variables['voice'].get(),
            'speechrate': self.variables['speechrate'].get(),
            'pitchrate': self.variables['pitchrate'].get(),
        }

    def exec_synthesis(self, text: str):
        raise NotImplementedError


class LocalVoiceArgs(VoiceArgs):
    """本地双引擎（IndexTTS2 / Qwen3-TTS）音源、默认情绪与倍率语速选择面板。"""

    def __init__(self, master, screenzoom, voice: str = '', speech_rate: int = 0, pitch_rate: int = 0):
        super().__init__(master, screenzoom, service='Local', voice=voice, speech_rate=speech_rate, pitch_rate=0)
        self.TTS = Local_TTS_engine
        self._voices_cache = {}

        # 解析传入的 voice 字符串
        init_engine = Local_TTS_engine.DEFAULT_ENGINE
        init_voice = ''
        init_emotion = 'neutral'
        if voice and voice != 'NA':
            try:
                init_engine, init_voice, init_emotion = parse_local_voice_spec(
                    voice, default_engine=Local_TTS_engine.DEFAULT_ENGINE
                )
            except Exception:
                init_voice = voice

        init_speed = speechrate_to_speed(speech_rate)
        self.variables = {
            'engine': tk.StringVar(master=self, value=init_engine),
            'voice': tk.StringVar(master=self, value=init_voice),
            'emotion': tk.StringVar(master=self, value=init_emotion),
            'speed': tk.DoubleVar(master=self, value=init_speed),
            'speed_text': tk.StringVar(master=self, value=f"{init_speed:.2f}x"),
            'pitchrate': tk.IntVar(master=self, value=0),
        }

        self.frames = {
            'voice': ttk.Frame(master=self),
            'desc': ttk.Frame(master=self),
            'emotion': ttk.Frame(master=self),
            'engine': ttk.Frame(master=self),
            'speed': ttk.Frame(master=self),
        }
        self.labels = {
            'voice': ttk.Label(master=self.frames['voice'], text=tr('音色：'), width=9),
            'desc': ttk.Label(master=self.frames['desc'], text=tr('人设：'), width=9),
            'emotion': ttk.Label(master=self.frames['emotion'], text=tr('默认情绪：'), width=9),
            'engine': ttk.Label(master=self.frames['engine'], text=tr('合成引擎：'), width=9),
            'speed': ttk.Label(master=self.frames['speed'], text=tr('语速倍率：'), width=9),
        }
        self.desc_label = ttk.Label(
            master=self.frames['desc'],
            text=tr('选择音色后显示简介'),
            bootstyle='secondary',
            anchor='w',
        )
        self.inputs = {
            'voice': DictCombobox(master=self.frames['voice'], textvariable=self.variables['voice']),
            'desc': self.desc_label,
            'emotion': DictCombobox(master=self.frames['emotion'], textvariable=self.variables['emotion']),
            'engine': DictCombobox(master=self.frames['engine'], textvariable=self.variables['engine']),
            'speed': ttk.Scale(
                self.frames['speed'],
                from_=0.5,
                to=2.0,
                variable=self.variables['speed'],
                command=self._on_speed_changed,
            ),
        }

        speed_right = ttk.Frame(master=self.frames['speed'])
        ttk.Label(master=speed_right, textvariable=self.variables['speed_text'], width=6, anchor='center').pack(side='left', padx=2)
        ttk.Button(
            master=speed_right,
            text=tr('重置'),
            bootstyle='secondary-outline',
            command=self._reset_speed,
            width=5,
        ).pack(side='left', padx=2)

        voice_right = ttk.Frame(master=self.frames['voice'])
        ttk.Button(
            master=voice_right,
            text=tr('▶ 听原声'),
            bootstyle='info-outline',
            command=self.play_ref_sample,
            width=9,
        ).pack(side='left', padx=2)
        ttk.Button(
            master=voice_right,
            text=tr('+ 捏新音色'),
            bootstyle='success-outline',
            command=self.open_voice_design_dialog,
            width=10,
        ).pack(side='left', padx=2)

        self.addition = {
            'voice': voice_right,
            'desc': None,
            'emotion': ttk.Label(master=self.frames['emotion'], text=tr('剧本可用 #情绪 覆盖'), width=18),
            'engine': ttk.Button(
                master=self.frames['engine'],
                text=tr('刷新音色'),
                bootstyle='secondary-outline',
                command=self.refresh_from_server,
                width=10,
            ),
            'speed': speed_right,
        }

        self.inputs['engine'].update_dict({
            'Qwen3-TTS（自然/高保真）': 'qwen3',
            'IndexTTS2（强演技/情绪解耦）': 'indextts2',
        })
        self.inputs['voice'].bind('<<ComboboxSelected>>', self.on_voice_selected, '+')

        self.display_order = ['voice', 'desc', 'emotion', 'engine', 'speed']
        self.refresh_from_server()
        self.update_elements()
        self.update_items()

    def _on_speed_changed(self, _value=None):
        val = round(float(self.variables['speed'].get()) * 20) / 20.0
        val = max(0.5, min(2.0, val))
        self.variables['speed'].set(val)
        self.variables['speed_text'].set(f"{val:.2f}x")

    def _reset_speed(self):
        self.variables['speed'].set(1.0)
        self.variables['speed_text'].set("1.00x")

    def play_ref_sample(self):
        """零延迟直接播放当前选中音色的参考样本 ref.wav，无需启动 TTS 服务。"""
        vid = self.variables['voice'].get().strip()
        info = self._voices_cache.get(vid)
        ref_path = info.get('ref_audio', '') if info else ''
        if not ref_path:
            Messagebox().show_warning(
                message=tr('当前音色没有找到本地 ref.wav 参考音频。'),
                title=tr('无法播放'),
                parent=self,
            )
            return
        try:
            Audio(filepath=ref_path.replace('\\', '/')).preview(None)
        except Exception as E:
            Messagebox().show_error(message=f"{tr('播放参考音频失败：')}\n{E}", title=tr('播放失败'), parent=self)

    def open_voice_design_dialog(self):
        """打开内嵌『捏新音色』弹窗，调用本地 Qwen3-TTS VoiceDesign 并自动刷新选中。"""
        health = Local_TTS_engine.check_health()
        if health is None:
            Messagebox().show_warning(
                message=tr('本地 TTS 服务未启动，请先双击根目录的「1_启动本地TTS服务.bat」后再捏新音色。'),
                title=tr('TTS 服务未连接'),
                parent=self,
            )
            return
        dlg = VoiceDesignDialog(parent=self.winfo_toplevel(), screenzoom=self.sz)
        dlg.show()
        new_voice_id = dlg.result
        if new_voice_id:
            self.variables['voice'].set(new_voice_id)
            self.refresh_from_server()
            self.variables['voice'].set(new_voice_id)
            self.on_voice_selected(None)

    def refresh_from_server(self):
        voices = Local_TTS_engine.fetch_voices()
        self._voices_cache = {v['id']: v for v in voices}
        voice_dict = {}
        for v in voices:
            tag = '' if v.get('has_ref_audio', True) else ' [缺ref.wav]'
            label = f"{v.get('name', v['id'])} ({v['id']}){tag}"
            voice_dict[label] = v['id']

        cur_voice = self.variables['voice'].get()
        if cur_voice and cur_voice not in self._voices_cache:
            voice_dict[f"{cur_voice} (自定义)"] = cur_voice
        if not voice_dict:
            voice_dict['(音色库为空，请先在 voices/ 添加音色)'] = ''

        self.inputs['voice'].update_dict(voice_dict)

        emotions = Local_TTS_engine.fetch_emotions(cur_voice or None)
        emo_dict = {f"{e.get('label', e['key'])} ({e['key']})": e['key'] for e in emotions}
        self.inputs['emotion'].update_dict(emo_dict)
        self.on_voice_selected(None)

    def on_voice_selected(self, event):
        vid = self.variables['voice'].get()
        info = self._voices_cache.get(vid)
        if info:
            desc = info.get('description', '').strip()
            tags = info.get('tags') or []
            tag_str = f" [{' / '.join(tags)}]" if tags else ''
            self.desc_label.configure(text=(desc or vid) + tag_str)
            if event is not None and info.get('default_engine') in ('indextts2', 'qwen3'):
                self.variables['engine'].set(info['default_engine'])
        else:
            self.desc_label.configure(text=vid or tr('(无)'))

    def get_args(self) -> dict:
        vid = self.variables['voice'].get().strip()
        if not vid:
            raise ValueError(tr('必须选择一个本地音色！'))
        eng = self.variables['engine'].get().strip() or Local_TTS_engine.DEFAULT_ENGINE
        emo = self.variables['emotion'].get().strip() or 'neutral'
        voice_expr = f"Local::{eng}:{vid}:{emo}" if emo != 'neutral' else f"Local::{eng}:{vid}"
        speed = float(self.variables['speed'].get())
        return {
            'voice': voice_expr,
            'speechrate': speed_to_speechrate(speed),
            'pitchrate': 0,
        }

    def exec_synthesis(self, text: str):
        try:
            args = self.get_args()
        except ValueError as E:
            return False, str(E)
        try:
            this_TTS = Local_TTS_engine(
                name='preview',
                voice=args['voice'],
                speech_rate=args['speechrate'],
                pitch_rate=0,
                aformat='wav',
            )
            temp_path = str(home_dir / '.rplgen' / 'preview_tempfile.wav').replace('\\', '/')
            this_TTS.start(text=text.strip(), ofile=temp_path)
            return True, temp_path
        except Exception as E:
            print(WarningPrint('PrevFail', E))
            return False, f"{tr('语音合成失败：')}\n{E}"


class BeatsVoiceArgs(VoiceArgs):
    def __init__(self, master, screenzoom, medias, voice: str = '', speech_rate: int = 0, pitch_rate: int = 0):
        self.medias = medias
        self.se_list = self.medias.get_type('audio')
        super().__init__(master, screenzoom, service='Beats', voice=voice, speech_rate=0, pitch_rate=0)
        self.TTS = Beats_engine
        self.voice_lib = voice_lib[voice_lib.service == 'Beats'].copy() if len(voice_lib) > 0 else pd.DataFrame()

        init_voice = voice if (voice in self.voice_lib.index or voice.startswith('SE-')) else ''
        self.variables = {
            'voice': tk.StringVar(master=self, value=init_voice),
            'speechrate': tk.IntVar(master=self, value=0),
            'pitchrate': tk.IntVar(master=self, value=0),
        }
        self.frames = {'voice': ttk.Frame(master=self)}
        self.labels = {'voice': ttk.Label(master=self.frames['voice'], text=tr('节奏音：'), width=8)}
        self.inputs = {'voice': DictCombobox(master=self.frames['voice'], textvariable=self.variables['voice'])}
        self.addition = {'voice': ttk.Label(master=self.frames['voice'], text=init_voice or tr('(无)'), width=18)}

        all_beats = {}
        if len(self.voice_lib) > 0 and ('description_' + preference.lang) in self.voice_lib.columns:
            all_beats = pd.Series(self.voice_lib.index, index=self.voice_lib['description_' + preference.lang]).to_dict()
        else:
            all_beats = {k: k for k in Beats_engine.voice_list.keys()}
        for se in self.se_list:
            all_beats['SE-' + se] = 'SE-' + se
        self.inputs['voice'].update_dict(all_beats)

        self.display_order = ['voice']
        self.update_elements()
        self.update_items()

    def get_args(self) -> dict:
        v = self.variables['voice'].get().strip()
        if not v:
            raise ValueError(tr('必须选择一个音源！'))
        return {
            'voice': 'Beats::' + v,
            'speechrate': 0,
            'pitchrate': 0,
        }

    def exec_synthesis(self, text: str):
        try:
            args = self.get_args()
        except ValueError as E:
            return False, str(E)
        TTS_voice = args['voice'].split('::', 1)[1]
        try:
            this_TTS = self.TTS(
                name='preview',
                voice=TTS_voice,
                frame_rate=30,
                aformat='wav',
                medias=self.medias,
            )
            this_TTS.tx_method_specify(tx_method={'method': 'w2w', 'method_dur': 3})
            temp_path = str(home_dir / '.rplgen' / 'preview_tempfile.wav').replace('\\', '/')
            this_TTS.start(text=text, ofile=temp_path)
            return True, temp_path
        except Exception as E:
            print(WarningPrint('PrevFail', E))
            return False, tr('语音合成失败！检视控制台获取详细信息。')


class VoiceChooser(ttk.Frame):
    def __init__(self, master, screenzoom, medias, voice: str, speech_rate: int, pitch_rate: int, close_func):
        self.sz = screenzoom
        super().__init__(master, borderwidth=0)
        SZ_10 = int(10 * self.sz)
        SZ_5 = int(5 * self.sz)
        self.close_func = close_func
        self.running_thread = None

        if voice.startswith('Beats::'):
            service = 'Beats'
            speaker = voice[7:]
        elif voice.startswith('Local::'):
            service = 'Local'
            speaker = voice[7:]
        else:
            service = 'Local'
            speaker = voice

        self.title = ttk.Label(master=self, text=tr('选择音源'), font=(Link['system_font_family'], 15, 'bold'))
        self.argument_notebook = ttk.Notebook(master=self, bootstyle='primary')
        self.args_frame = {
            'Local': LocalVoiceArgs(
                master=self.argument_notebook,
                screenzoom=self.sz,
                voice=speaker,
                speech_rate=speech_rate,
                pitch_rate=pitch_rate,
            ),
            'Beats': BeatsVoiceArgs(
                master=self.argument_notebook,
                screenzoom=self.sz,
                voice=speaker if service == 'Beats' else '',
                speech_rate=0,
                pitch_rate=0,
                medias=medias,
            ),
        }
        self.service_name = {
            'zh': {'Local': '本地TTS', 'Beats': '节奏音'},
            'en': {'Local': 'Local TTS', 'Beats': 'Beats'},
        }.get(preference.lang, {'Local': '本地TTS', 'Beats': '节奏音'})

        for keyword in self.args_frame:
            self.argument_notebook.add(self.args_frame[keyword], text=self.service_name[keyword])
        self.argument_notebook.select(self.args_frame[service])

        self.preview_frame = ttk.Labelframe(master=self, text=tr('测试文本'), padding=(SZ_10, SZ_5, SZ_10, SZ_10))
        self.preview_text = ttk.Text(master=self.preview_frame, font=(Link['system_font_family'], 12), height=5, width=20)
        self.preview_text.insert('end', tr('在这里输入你想要合成的文本！'))
        self.preview_text.pack(fill='both', expand=True)

        self.button_frame = ttk.Frame(master=self)
        self.buttons = {
            'confirm': ttk.Button(master=self.button_frame, bootstyle='primary', text=tr('确定'), command=self.comfirm),
            'preview': ttk.Button(master=self.button_frame, bootstyle='info', text=tr('AI试听'), command=self.preview),
            'save': ttk.Button(master=self.button_frame, bootstyle='secondary', text=tr('保存'), command=self.savefile),
            'copy': ttk.Button(master=self.button_frame, bootstyle='secondary', text=tr('复制'), command=self.copy_args),
        }
        for keyword in self.buttons:
            self.buttons[keyword].pack(side='left', fill='x', expand=True, padx=SZ_10, ipady=SZ_5)
        self.update_items()

    def update_items(self):
        SZ_10 = int(10 * self.sz)
        SZ_5 = int(5 * self.sz)
        self.title.pack(side='top', fill='x', padx=SZ_10, pady=[SZ_10, SZ_5])
        self.argument_notebook.pack(side='top', fill='x', padx=SZ_10, pady=SZ_5)
        self.preview_frame.pack(side='top', fill='both', expand=True, padx=SZ_10, pady=SZ_5)
        self.button_frame.pack(side='top', fill='x', padx=SZ_10, pady=[SZ_5, SZ_10])

    def get_select_args(self) -> VoiceArgs:
        service_name: str = self.argument_notebook.tab(self.argument_notebook.select(), 'text')
        service = {value: key for key, value in self.service_name.items()}[service_name]
        return self.args_frame[service]

    def copy_args(self):
        this_VoiceArgs = self.get_select_args()
        try:
            args = this_VoiceArgs.get_args()
        except ValueError as E:
            Messagebox().show_error(message=str(E), title=tr('错误'), parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append('\t'.join([str(x) for x in args.values()]))

    def comfirm(self):
        this_VoiceArgs = self.get_select_args()
        try:
            args = this_VoiceArgs.get_args()
            self.close_func(result=args)
        except ValueError as E:
            Messagebox().show_error(message=str(E), title=tr('错误'), parent=self)
            return

    def preview_command(self) -> bool:
        this_VoiceArgs = self.get_select_args()
        ptext = self.preview_text.get('0.0', 'end')
        status, message = this_VoiceArgs.exec_synthesis(text=ptext)
        if status:
            try:
                Audio(filepath=message).preview(None)
                return True
            except Exception as E:
                print(WarningPrint('AuPlayFail', E))
                self.message = ['播放失败', '无法播放音频文件！']
                return False
        else:
            self.message = ['合成失败', message]
            return False

    def savefile_command(self) -> bool:
        this_VoiceArgs = self.get_select_args()
        ptext = self.preview_text.get('0.0', 'end')
        status, message = this_VoiceArgs.exec_synthesis(text=ptext)
        if status:
            try:
                voice_this = this_VoiceArgs.variables['voice'].get()
                default_filename = voice_this.split(':')[0] + '_' + mod62_timestamp() + '.wav'
                save_path = asksaveasfilename(initialfile=default_filename, filetypes=[('音频文件', '*.wav')])
                if save_path != '':
                    copy(message, save_path)
                    return True
                return False
            except Exception as E:
                print(WarningPrint('SaveFail', E))
                self.message = ['保存失败', '无法保存音频文件！']
                return False
        else:
            self.message = ['合成失败', message]
            return False

    def preview(self):
        self.message = None
        if self.running_thread and self.running_thread.is_alive():
            return
        self.running_thread = threading.Thread(target=self.preview_command)
        self.running_thread.start()
        self.after(500, self.wait_message)

    def savefile(self):
        self.message = None
        if self.running_thread and self.running_thread.is_alive():
            return
        self.running_thread = threading.Thread(target=self.savefile_command)
        self.running_thread.start()
        self.after(500, self.wait_message)

    def wait_message(self):
        if not self.running_thread.is_alive():
            if self.message:
                title, message = self.message
                Messagebox().show_error(message=message, title=title, parent=self)
        else:
            self.after(500, self.wait_message)


class VoiceChooserDialog(Dialog):
    def __init__(self, screenzoom, medias, parent=None, title="选择语音音源", voice='', speechrate=0, pitchrate=0):
        super().__init__(parent, title, alert=False)
        self.sz = screenzoom
        self.voice = voice
        self.speech_rate = speechrate
        self.pitch_rate = pitchrate
        self.medias = medias

    def close_dialog(self, result=None):
        self._result = result
        self._toplevel.destroy()

    def create_body(self, master):
        self.voice_chooser = VoiceChooser(
            master,
            screenzoom=self.sz,
            medias=self.medias,
            voice=self.voice,
            speech_rate=self.speech_rate,
            pitch_rate=self.pitch_rate,
            close_func=self.close_dialog,
        )
        self.voice_chooser.pack(fill='both', expand=True)

    def create_buttonbox(self, master):
        pass


class VoiceDesignDialog(Dialog):
    """内嵌『捏新音色』弹窗：调用本地 TTS 服务的 /voice_design (Qwen3-TTS VoiceDesign)。"""

    DEFAULT_SAMPLE = '雨声敲打着旧书店的玻璃窗，柜台上的油灯微微摇曳，仿佛在等待某位迟到的访客。'

    def __init__(self, parent=None, screenzoom: float = 1.0, title: str = '捏新音色（Qwen3-TTS VoiceDesign）'):
        super().__init__(parent, title, alert=False)
        self.sz = screenzoom
        self._busy = False

    def create_body(self, master):
        SZ_8 = int(8 * self.sz)
        SZ_4 = int(4 * self.sz)

        box = ttk.Frame(master, padding=SZ_8)
        box.pack(fill='both', expand=True)

        self.var_id = tk.StringVar(master=box, value='custom_voice_01')
        self.var_name = tk.StringVar(master=box, value='自定义角色')
        self.var_gender = tk.StringVar(master=box, value='neutral')
        self.var_engine = tk.StringVar(master=box, value='qwen3')
        self.var_seed = tk.StringVar(master=box, value='42')
        self.var_tags = tk.StringVar(master=box, value='自定义, 跑团')
        self.var_status = tk.StringVar(master=box, value='')

        def add_row(label_text, widget_fn):
            row = ttk.Frame(box)
            row.pack(fill='x', pady=SZ_4)
            ttk.Label(row, text=label_text, width=14, anchor='w').pack(side='left', padx=(0, SZ_4))
            w = widget_fn(row)
            w.pack(side='left', fill='x', expand=True)
            return w

        add_row(tr('音色 ID（英文）：'), lambda r: ttk.Entry(r, textvariable=self.var_id, width=28))
        add_row(tr('中文显示名：'), lambda r: ttk.Entry(r, textvariable=self.var_name, width=28))

        row_meta = ttk.Frame(box)
        row_meta.pack(fill='x', pady=SZ_4)
        ttk.Label(row_meta, text=tr('性别 / 引擎：'), width=14, anchor='w').pack(side='left', padx=(0, SZ_4))
        cb_gender = DictCombobox(row_meta, textvariable=self.var_gender, width=10)
        cb_gender.update_dict({'中性': 'neutral', '男': 'male', '女': 'female'})
        cb_gender.pack(side='left', padx=(0, SZ_8))
        cb_eng = DictCombobox(row_meta, textvariable=self.var_engine, width=18)
        cb_eng.update_dict({'Qwen3-TTS（自然）': 'qwen3', 'IndexTTS2（强演技）': 'indextts2'})
        cb_eng.pack(side='left', fill='x', expand=True)

        row_seed = ttk.Frame(box)
        row_seed.pack(fill='x', pady=SZ_4)
        ttk.Label(row_seed, text=tr('随机种子 / 标签：'), width=14, anchor='w').pack(side='left', padx=(0, SZ_4))
        ttk.Entry(row_seed, textvariable=self.var_seed, width=8).pack(side='left', padx=(0, SZ_8))
        ttk.Entry(row_seed, textvariable=self.var_tags, width=22).pack(side='left', fill='x', expand=True)

        ttk.Label(box, text=tr('音色风格描述（越具体效果越好）：'), anchor='w').pack(fill='x', pady=(SZ_8, SZ_4))
        self.txt_desc = ttk.Text(box, height=3, width=46, font=(Link['system_font_family'], 10))
        self.txt_desc.insert('end', '沉稳温柔的青年女性声音，语速适中，略带悬疑故事讲述者的神秘感，吐字清晰自然。')
        self.txt_desc.pack(fill='x', pady=(0, SZ_4))

        ttk.Label(box, text=tr('参考样本台词（用于生成 ref.wav）：'), anchor='w').pack(fill='x', pady=(SZ_4, SZ_4))
        self.txt_sample = ttk.Text(box, height=2, width=46, font=(Link['system_font_family'], 10))
        self.txt_sample.insert('end', self.DEFAULT_SAMPLE)
        self.txt_sample.pack(fill='x', pady=(0, SZ_4))

        self.lbl_status = ttk.Label(box, textvariable=self.var_status, bootstyle='info', anchor='w')
        self.lbl_status.pack(fill='x', pady=(SZ_4, SZ_4))

        btn_row = ttk.Frame(box)
        btn_row.pack(fill='x', pady=(SZ_4, 0))
        self.btn_submit = ttk.Button(
            btn_row,
            text=tr('生成并保存到音色库'),
            bootstyle='success',
            command=self._on_submit,
        )
        self.btn_submit.pack(side='left', fill='x', expand=True, padx=(0, SZ_4))
        self.btn_cancel = ttk.Button(
            btn_row,
            text=tr('取消'),
            bootstyle='secondary',
            command=self._on_cancel,
        )
        self.btn_cancel.pack(side='left', padx=(SZ_4, 0))

    def create_buttonbox(self, master):
        pass

    def _on_cancel(self):
        if self._busy:
            return
        self._result = None
        self._toplevel.destroy()

    def _on_submit(self):
        if self._busy:
            return
        vid = self.var_id.get().strip()
        if not re.match(r'^[A-Za-z0-9_-]{2,48}$', vid):
            Messagebox().show_warning(
                message=tr('音色 ID 只能包含英文字母、数字、下划线或连字符（2~48位），例如 npc_butler。'),
                title=tr('格式错误'),
                parent=self._toplevel,
            )
            return
        desc = self.txt_desc.get('0.0', 'end').strip()
        sample = self.txt_sample.get('0.0', 'end').strip()
        if not desc or not sample:
            Messagebox().show_warning(
                message=tr('音色描述和参考样本台词不能为空。'),
                title=tr('缺少内容'),
                parent=self._toplevel,
            )
            return
        try:
            seed = int(self.var_seed.get().strip() or '42')
        except ValueError:
            seed = 42

        tags = [t.strip() for t in re.split(r'[,，、\s]+', self.var_tags.get().strip()) if t.strip()]
        payload = {
            'voice_id': vid,
            'name': self.var_name.get().strip() or vid,
            'description': desc,
            'sample_text': sample,
            'default_engine': self.var_engine.get().strip() or 'qwen3',
            'gender': self.var_gender.get().strip() or 'neutral',
            'tags': tags,
            'seed': seed,
            'save_to_library': True,
        }

        self._busy = True
        self.btn_submit.configure(state='disabled')
        self.btn_cancel.configure(state='disabled')
        self.var_status.set(tr('正在调用 Qwen3-TTS VoiceDesign 生成音色，首次加载约需 10~20 秒...'))

        def worker():
            try:
                url = f"{Local_TTS_engine.SERVER_URL.rstrip('/')}/voice_design"
                resp = requests.post(url, json=payload, timeout=240)
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                self._toplevel.after(0, lambda: self._on_done(True, vid, data))
            except Exception as exc:
                err_msg = str(exc)
                self._toplevel.after(0, lambda: self._on_done(False, vid, err_msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_done(self, ok: bool, vid: str, payload):
        self._busy = False
        if ok:
            self.var_status.set(tr('生成成功！已保存到音色库。'))
            # 自动试听刚生成的 ref.wav
            try:
                ref_audio = (payload.get('voice') or {}).get('ref_audio')
                if ref_audio:
                    Audio(filepath=str(ref_audio).replace('\\', '/')).preview(None)
            except Exception:
                pass
            self._result = vid
            self._toplevel.destroy()
        else:
            self.btn_submit.configure(state='normal')
            self.btn_cancel.configure(state='normal')
            self.var_status.set(tr('生成失败，请检查 TTS 服务日志。'))
            Messagebox().show_error(
                message=f"{tr('捏音色失败：')}\n{payload}",
                title=tr('生成失败'),
                parent=self._toplevel,
            )
