#!/usr/bin/env python
# coding: utf-8
# 本地离线语音合成调度模块（支持 角色#情绪,seed=N 行内标注 + 按引擎分组批量调度）

from collections import defaultdict
import os
import re
from typing import Any, Dict, List, Optional
import pandas as pd

from .ScriptParser import RplGenLog, CharTable, MediaDef
from .ProjConfig import Config
from .TTSengines import Local_TTS_engine, Beats_engine
from .Exceptions import WarningPrint, RplGenError, SynthesisError, SynthPrint, ParserError
from .FilePaths import Filepath
from .Medias import Audio
from .Utils import mod62_timestamp, EDITION


class SpeechSynthesizer:
    def __init__(
        self,
        rplgenlog: RplGenLog,
        chartab: CharTable,
        mediadef: MediaDef,
        output_path: str,
        config: Config = Config(),
    ) -> None:
        self.config = config
        self.medias: MediaDef = mediadef
        self.output_path = output_path
        self.charactor_table = chartab.execute()
        self.charactor_table['TTS'] = self.bulid_tts_engine()
        self.rgl: RplGenLog = rplgenlog
        self.is_terminated = False

    def bulid_tts_engine(self) -> pd.Series:
        TTS = pd.Series(index=self.charactor_table.index, dtype='object')
        for key, value in self.charactor_table.iterrows():
            try:
                voice_val = value.Voice
                if (voice_val != voice_val) or (str(voice_val).strip() in ('', 'NA', 'None')):
                    TTS[key] = None
                elif str(voice_val).startswith('Beats::'):
                    TTS[key] = Beats_engine(
                        name=key,
                        voice=str(voice_val)[7:],
                        frame_rate=self.config.frame_rate,
                        medias=self.medias,
                    )
                else:
                    # 所有非 Beats 的音源统一走本地双引擎 TTS 服务
                    TTS[key] = Local_TTS_engine(
                        name=key,
                        voice=str(voice_val),
                        speech_rate=int(value.SpeechRate),
                        pitch_rate=int(value.PitchRate),
                    )
            except ModuleNotFoundError as E:
                raise RplGenError('ImportErr', E)
            except ValueError as E:
                print(WarningPrint('BadSpeaker', str(E)))
                TTS[key] = None
            except SynthesisError as E:
                raise E
        return TTS

    def execute(self) -> int:
        tx_method_default = {'method': 'all', 'method_dur': 0}
        tx_dur_default = 5

        # Pass 1: 收集待合成任务（Beats 与已有音频立即处理；LocalTTS 按引擎分组以减少 10G 显存切换）
        pending_local_tasks: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

        for section in self.rgl.struct.keys():
            if self.is_terminated:
                return 2

            i = int(section) + 1
            this_section: dict = self.rgl.struct[section]

            if this_section['type'] == 'set':
                if this_section['target'] == 'tx_method_default':
                    tx_method_default = this_section['value']
                elif this_section['target'] == 'tx_dur_default':
                    tx_dur_default = int(this_section['value'])
                continue
            elif this_section['type'] != 'dialog':
                continue

            if '{*}' not in this_section['sound_set'].keys():
                continue

            this_asterisk: dict = this_section['sound_set']['{*}']

            if this_asterisk['sound'] is None:
                if 'specified_speech' in this_asterisk.keys():
                    this_content = this_asterisk['specified_speech']
                else:
                    this_content = this_section['content']

                this_name: dict = this_section['charactor_set']['0']
                this_name_key: str = this_name['name'] + '.' + this_name['subtype']
                if this_name_key not in self.charactor_table.index:
                    print(WarningPrint('UndefChar', this_name_key))
                    continue

                this_TTS_engine = self.charactor_table.loc[this_name_key, 'TTS']
                if this_TTS_engine is None:
                    print(WarningPrint('CharNoVoice', this_name_key))
                    continue

                if isinstance(this_TTS_engine, Local_TTS_engine):
                    inline_emotion: Optional[str] = this_name.get('emotion')
                    inline_seed: Optional[int] = this_name.get('seed')
                    pending_local_tasks[this_TTS_engine.engine].append(
                        {
                            'section': section,
                            'i': i,
                            'engine': this_TTS_engine,
                            'content': this_content,
                            'emotion': inline_emotion,
                            'seed': inline_seed,
                        }
                    )
                    continue

                # Beats_engine 立即合成
                if type(this_TTS_engine) is Beats_engine:
                    tx_method = this_section['tx_method'].copy()
                    if tx_method['method'] == 'default':
                        tx_method = tx_method_default.copy()
                    if tx_method['method_dur'] == 'default':
                        tx_method['method_dur'] = tx_dur_default
                    if tx_method['method'] not in ['all', 'w2w', 'l2l', 'run']:
                        raise ParserError('UnrecPBbTxM', tx_method['method'], str(i + 1))
                    this_TTS_engine.tx_method_specify(tx_method)

                result = self.synthesizer(this_TTS_engine, content=this_content, i=i)
                if not self._apply_synth_result(this_section, result):
                    return 1
            else:
                this_asterisk_synth: dict = {}
                if this_asterisk['sound'] in self.medias.struct.keys():
                    this_audio_obj: Audio = self.medias.instance_execute(
                        self.medias.struct[this_asterisk['sound']]
                    )
                elif os.path.isfile(this_asterisk['sound'][1:-1]):
                    this_audio_obj: Audio = Audio(this_asterisk['sound'][1:-1])
                else:
                    print(WarningPrint('BadAuFile', this_asterisk['sound']))
                    continue
                this_asterisk_synth['sound'] = this_asterisk['sound']
                this_asterisk_synth['time'] = round(this_audio_obj.media.get_length(), 2)
                this_section['sound_set']['*'] = this_asterisk_synth
                this_section['sound_set'].pop('{*}')

        # Pass 2: 按引擎分组执行 LocalTTS 批量合成（同一引擎一次性跑完，避免反复卸载/加载显存）
        if pending_local_tasks:
            health = Local_TTS_engine.check_health()
            active_eng = health.get('active_engine') if health else None
            engine_order = list(pending_local_tasks.keys())
            if active_eng in engine_order:
                engine_order.remove(active_eng)
                engine_order.insert(0, active_eng)

            total_tasks = sum(len(v) for v in pending_local_tasks.values())
            print(
                f"[LocalTTS] 按引擎分组批量合成：共 {total_tasks} 条，"
                f"执行顺序: {', '.join(f'{e}({len(pending_local_tasks[e])}条)' for e in engine_order)}"
            )

            for eng_name in engine_order:
                for task in pending_local_tasks[eng_name]:
                    if self.is_terminated:
                        return 2
                    result = self.synthesizer(
                        task['engine'],
                        content=task['content'],
                        i=task['i'],
                        emotion=task['emotion'],
                        seed=task['seed'],
                    )
                    this_section = self.rgl.struct[task['section']]
                    if not self._apply_synth_result(this_section, result):
                        return 1

        return 0

    def _apply_synth_result(self, this_section: dict, result: str) -> bool:
        this_asterisk_synth: dict = {}
        if result == 'Fatal':
            print(SynthesisError('FatalError'))
            return False
        elif result == 'Empty':
            this_asterisk_synth['sound'] = 'NA'
            this_asterisk_synth['time'] = 1.0
        else:
            this_asterisk_synth['sound'] = "'" + Filepath(result).relative() + "'"
            this_audio_obj = Audio(result)
            this_asterisk_synth['time'] = round(this_audio_obj.media.get_length(), 2)
        this_section['sound_set']['*'] = this_asterisk_synth
        this_section['sound_set'].pop('{*}')
        return True

    def synthesizer(
        self,
        TTS_engine_obj,
        content: str,
        i: int,
        emotion: Optional[str] = None,
        seed: Optional[int] = None,
    ) -> str:
        ofile = f"{self.output_path}auto_AU_{i}_{mod62_timestamp()}.wav"
        content = TTS_engine_obj.clean_ts(content)
        if re.findall(r'\w+', content) == []:
            print(WarningPrint('EmptyText', str(i)))
            return 'Empty'
        for time_retry in range(1, 4):
            try:
                if isinstance(TTS_engine_obj, Local_TTS_engine):
                    TTS_engine_obj.start(text=content, ofile=ofile, emotion=emotion, seed=seed)
                else:
                    TTS_engine_obj.start(text=content, ofile=ofile)
                return ofile
            except Exception as E:
                print(WarningPrint('SynthFail', str(i), str(time_retry), E))
        return 'Fatal'

    def terminate(self):
        self.is_terminated = True

    def main(self) -> int:
        print(SynthPrint('Welcome', EDITION))
        print(SynthPrint('SaveAt', self.output_path))
        print(SynthPrint('SthBegin'))
        flag = self.execute()
        print(SynthPrint('Refresh'))
        if flag == 0:
            print(SynthPrint('Done'))
        else:
            print(SynthPrint('Breaked'))
        return flag
