# Voice AI v3.7.1 Echo Fix Patch

This patch prevents the assistant from hearing its own Piper TTS output.

## Usage

Place `patch_echo_v3_7_1.py` in the same folder as `app_realtime_v3_7.py`, then run:

```powershell
python patch_echo_v3_7_1.py
python app_realtime_v3_7_1.py
```

## New controls

```text
/echo status
/echo off
/echo on
```

## New environment variables

```powershell
$env:ECHO_GUARD_ENABLED="1"
$env:TTS_COOLDOWN_MS="900"
$env:MIN_TRANSCRIPT_CHARS="8"
$env:MIN_AUDIO_PEAK="0.010"
```

If your mic still hears the speaker, increase cooldown:

```powershell
$env:TTS_COOLDOWN_MS="1500"
```

If quiet speech is ignored, lower peak threshold:

```powershell
$env:MIN_AUDIO_PEAK="0.006"
```
