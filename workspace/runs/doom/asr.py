from faster_whisper import WhisperModel
m=WhisperModel('base',device='cpu',compute_type='int8',cpu_threads=4)
ss,info=m.transcribe('movie.wav',beam_size=1,vad_filter=True,condition_on_previous_text=False)
print(info.language,flush=True)
for s in ss:print(round(s.start),s.text,flush=True)
