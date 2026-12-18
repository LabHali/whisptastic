#!/usr/bin/env python3
# Copyright (C) 2026 LabHali
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reproducible speech-recognition benchmark for Whisptastic.

Downloads selected FLEURS (CC-BY-4.0) clips by ID into a cache directory,
runs each candidate model inside Whisptastic's bubblewrap sandbox (CPU and
AMD Vulkan GPU, one model at a time, nice -n 19), and computes normalised
Word Error Rate (WER), real-time factor (RTF), and peak RAM (Max RSS).
"""

import argparse
import csv
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import time
import unicodedata
import urllib.request
import wave

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

import backend  # noqa: E402

MANIFEST_PATH = Path(__file__).with_name('manifest.json')
RESULTS_JSON = Path(__file__).with_name('results.json')
RESULTS_CSV = Path(__file__).with_name('results.csv')
DEFAULT_CACHE = Path.home() / '.cache' / 'whisptastic-bench'

# All current catalog models plus laptop-sized candidates supported by whisper.cpp 1.9.5.
BENCH_MODELS = [
    {
        'id': 'parakeet-compact',
        'name': 'Parakeet TDT 0.6B v3 (q4_k)',
        'file': 'ggml-parakeet-tdt-0.6b-v3-q4_k.bin',
        'engine': 'parakeet',
        'in_catalog': True,
        'languages': ['de', 'en'],
        'license': 'CC-BY-4.0',
        'url': 'https://huggingface.co/ggml-org/parakeet-GGUF/resolve/main/ggml-parakeet-tdt-0.6b-v3-q4_k.bin',
    },
    {
        'id': 'parakeet-precise',
        'name': 'Parakeet TDT 0.6B v3 (q8_0)',
        'file': 'ggml-parakeet-tdt-0.6b-v3-q8_0.bin',
        'engine': 'parakeet',
        'in_catalog': True,
        'languages': ['de', 'en'],
        'license': 'CC-BY-4.0',
        'url': 'https://huggingface.co/ggml-org/parakeet-GGUF/resolve/main/ggml-parakeet-tdt-0.6b-v3-q8_0.bin',
    },
    {
        'id': 'parakeet-f16',
        'name': 'Parakeet TDT 0.6B v3 (f16)',
        'file': 'ggml-parakeet-tdt-0.6b-v3-f16.bin',
        'engine': 'parakeet',
        'in_catalog': False,
        'languages': ['de', 'en'],
        'license': 'CC-BY-4.0',
        'url': 'https://huggingface.co/ggml-org/parakeet-GGUF/resolve/main/ggml-parakeet-tdt-0.6b-v3-f16.bin',
    },
    {
        'id': 'whisper-turbo',
        'name': 'Whisper large-v3-turbo (q5_0)',
        'file': 'ggml-large-v3-turbo-q5_0.bin',
        'engine': 'whisper',
        'in_catalog': True,
        'languages': ['de', 'en'],
        'license': 'MIT',
        'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin',
    },
    {
        'id': 'whisper-turbo-q8',
        'name': 'Whisper large-v3-turbo (q8_0)',
        'file': 'ggml-large-v3-turbo-q8_0.bin',
        'engine': 'whisper',
        'in_catalog': False,
        'languages': ['de', 'en'],
        'license': 'MIT',
        'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q8_0.bin',
    },
    {
        'id': 'whisper-large-v3-q5',
        'name': 'Whisper large-v3 (q5_0)',
        'file': 'ggml-large-v3-q5_0.bin',
        'engine': 'whisper',
        'in_catalog': False,
        'languages': ['de', 'en'],
        'license': 'MIT',
        'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-q5_0.bin',
    },
    {
        'id': 'whisper-medium',
        'name': 'Whisper medium (q5_0)',
        'file': 'ggml-medium-q5_0.bin',
        'engine': 'whisper',
        'in_catalog': True,
        'languages': ['de', 'en'],
        'license': 'MIT',
        'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-medium-q5_0.bin',
    },
    {
        'id': 'whisper-small',
        'name': 'Whisper small (f16)',
        'file': 'ggml-small.bin',
        'engine': 'whisper',
        'in_catalog': True,
        'languages': ['de', 'en'],
        'license': 'MIT',
        'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin',
    },
    {
        'id': 'whisper-base',
        'name': 'Whisper base (f16)',
        'file': 'ggml-base.bin',
        'engine': 'whisper',
        'in_catalog': True,
        'languages': ['de', 'en'],
        'license': 'MIT',
        'url': 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin',
    },
    {
        'id': 'distil-large-v3.5',
        'name': 'Distil-Whisper large-v3.5 (f16, EN only)',
        'file': 'ggml-distil-large-v3.5.bin',
        'engine': 'whisper',
        'in_catalog': False,
        'languages': ['en'],
        'license': 'MIT',
        'url': 'https://huggingface.co/distil-whisper/distil-large-v3.5-ggml/resolve/main/ggml-model.bin',
    },
]


def normalize_text(text):
    """Normalise text for WER: lowercase, strip punctuation, keep numbers as written."""
    text = unicodedata.normalize('NFKC', text).lower()
    # Turn hyphens/dashes/slashes between words into spaces so compound splits stay fair.
    text = re.sub(r'[-–—/]', ' ', text)
    # Strip punctuation/symbols except dots/commas directly between two digits (e.g. 10.000, 3.5).
    out = []
    n = len(text)
    for i, ch in enumerate(text):
        cat = unicodedata.category(ch)
        if cat.startswith(('P', 'S')):
            if ch in '.,' and i > 0 and i + 1 < n and text[i - 1].isdigit() and text[i + 1].isdigit():
                out.append(ch)
            continue
        out.append(ch)
    return ' '.join(''.join(out).split())


def edit_distance(ref_words, hyp_words):
    """Standard Levenshtein word edit distance."""
    m, n = len(ref_words), len(hyp_words)
    if m == 0:
        return n
    if n == 0:
        return m
    prev = list(range(n + 1))
    curr = [0] * (n + 1)
    for i in range(1, m + 1):
        curr[0] = i
        r = ref_words[i - 1]
        for j in range(1, n + 1):
            cost = 0 if r == hyp_words[j - 1] else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev, curr = curr, prev
    return prev[n]


def download_file(url, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size > 0:
        return
    tmp = dest.with_suffix(dest.suffix + '.part')
    print(f'Downloading {url} -> {dest}', flush=True)
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def ensure_pcm16_wav(wav_path):
    """Ensure wav_path is 16 kHz mono 16-bit PCM WAV (FLEURS ships IEEE float WAV)."""
    try:
        with wave.open(str(wav_path), 'rb') as wf:
            if wf.getnchannels() == 1 and wf.getsampwidth() == 2 and wf.getframerate() == 16000:
                return
    except wave.Error:
        pass
    tmp = wav_path.with_suffix('.pcm16.wav')
    subprocess.run(
        ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(wav_path),
         '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', str(tmp)],
        check=True,
    )
    tmp.replace(wav_path)
    with wave.open(str(wav_path), 'rb') as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != 16000:
            raise RuntimeError(f'Unexpected WAV format after conversion in {wav_path}')


def prepare_audio(manifest, cache_dir):
    """Download FLEURS test archives (if needed) and extract only the manifest clips."""
    audio_dir = cache_dir / 'audio'
    audio_dir.mkdir(parents=True, exist_ok=True)
    for lang, info in manifest['languages'].items():
        lang_dir = audio_dir / lang
        lang_dir.mkdir(parents=True, exist_ok=True)
        wanted = {clip['wav'] for clip in info['clips']}
        missing = {w for w in wanted if not (lang_dir / w).is_file()}
        if missing:
            tar_path = audio_dir / f'fleurs_{lang}_test.tar.gz'
            download_file(info['audio_tar_url'], tar_path)
            print(f'[{lang}] extracting {len(missing)} clips from {tar_path.name}...', flush=True)
            extracted = 0
            with tarfile.open(tar_path, 'r:gz') as tf:
                for member in tf:
                    base = Path(member.name).name
                    if base in missing and member.isfile():
                        src = tf.extractfile(member)
                        if src is not None:
                            (lang_dir / base).write_bytes(src.read())
                            extracted += 1
            if extracted != len(missing):
                raise RuntimeError(f'[{lang}] expected {len(missing)} clips, extracted {extracted}')
        for w in wanted:
            ensure_pcm16_wav(lang_dir / w)
        print(f'[{lang}] verified {len(wanted)} clips (16 kHz mono 16-bit WAV)', flush=True)


def locate_model(model_spec, cache_dir):
    """Find model in Whisptastic's installed dir first, then benchmark cache."""
    installed = backend.MODELS / model_spec['file']
    if installed.is_file():
        return installed
    cached = cache_dir / 'models' / model_spec['file']
    if cached.is_file():
        return cached
    return None


def download_models(cache_dir, model_ids=None):
    for m in BENCH_MODELS:
        if model_ids and m['id'] not in model_ids:
            continue
        if locate_model(m, cache_dir) is not None:
            continue
        download_file(m['url'], cache_dir / 'models' / m['file'])


def _with_sandbox_time(cmd):
    """Wrap the sandboxed command with /usr/bin/time -f BENCH_MAXRSS=%M inside bwrap."""
    if not Path('/usr/bin/time').is_file():
        return cmd
    seal_idx = cmd.index('--remount-ro')
    sep = cmd.index('--')
    return (
        cmd[:seal_idx]
        + ['--ro-bind', '/usr/bin/time', '/bin/time']
        + cmd[seal_idx:sep + 1]
        + ['/bin/time', '-f', 'BENCH_MAXRSS=%M']
        + cmd[sep + 1:]
    )


def run_one_clip(engine, model_path, wav_path, language, gpu_dev, threads=4):
    """Run one clip through Whisptastic's bwrap sandbox under nice -n 19.

    Returns (transcript_text, wall_seconds, max_rss_kb).
    """
    if engine == 'parakeet':
        cmd = backend.parakeet_command(threads=threads, model=model_path, gpu=gpu_dev)
    else:
        cmd = backend.whisper_command(language=language, threads=threads, model=model_path, gpu=gpu_dev)
    full_cmd = ['nice', '-n', '19', *backend.limited(_with_sandbox_time(cmd), backend.ENGINE_FILE_LIMIT)]
    with open(wav_path, 'rb') as fin:
        t0 = time.monotonic()
        proc = subprocess.Popen(
            full_cmd,
            stdin=fin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd='/',
            env={},
            start_new_session=True,
        )
        assert proc.stdout is not None and proc.stderr is not None
        out_data = proc.stdout.read()
        err_data = proc.stderr.read()
        proc.stdout.close()
        proc.stderr.close()
        _, status, rusage = os.wait4(proc.pid, 0)
        elapsed = time.monotonic() - t0
        proc.returncode = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status)
    if proc.returncode != 0:
        raise RuntimeError(
            f'Engine failed (exit {proc.returncode}) on {wav_path.name}: {err_data[-400:].decode("utf-8", "replace")}'
        )
    text = out_data.decode('utf-8', errors='replace').strip()
    m = re.search(rb'BENCH_MAXRSS=(\d+)', err_data)
    max_rss_kb = int(m.group(1)) if m else rusage.ru_maxrss
    return text, elapsed, max_rss_kb


def evaluate_model(model_spec, model_path, manifest, cache_dir, gpu_dev, devices, threads=4, cpu_limit_clips=0, prev_result=None):
    """Measure one model on all supported languages and requested devices."""
    file_bytes = model_path.stat().st_size
    result = {
        'id': model_spec['id'],
        'name': model_spec['name'],
        'file': model_spec['file'],
        'engine': model_spec['engine'],
        'in_catalog': model_spec['in_catalog'],
        'languages_supported': model_spec['languages'],
        'license': model_spec['license'],
        'bytes': file_bytes,
        'size_mb': round(file_bytes / (1024 * 1024), 1),
        'runs': dict(prev_result.get('runs', {})) if prev_result else {},
    }
    for dev in devices:
        dev_arg = gpu_dev if dev == 'gpu' else None
        if dev == 'gpu' and dev_arg is None:
            continue
        dev_stats = {'languages': {}, 'total_audio_s': 0.0, 'total_wall_s': 0.0, 'peak_ram_mb': 0.0}
        total_edits = 0
        total_ref_words = 0
        peak_rss_kb = 0
        for lang in model_spec['languages']:
            clips = manifest['languages'][lang]['clips']
            if dev == 'cpu' and cpu_limit_clips > 0:
                clips = clips[:cpu_limit_clips]
            lang_dir = cache_dir / 'audio' / lang
            edits = 0
            ref_words_total = 0
            tech_edits = 0
            tech_ref_words = 0
            audio_s = 0.0
            wall_s = 0.0
            for idx, clip in enumerate(clips, 1):
                wav_path = lang_dir / clip['wav']
                hyp, elapsed, max_rss_kb = run_one_clip(
                    model_spec['engine'], model_path, wav_path, lang, dev_arg, threads=threads
                )
                ref_norm = normalize_text(clip['reference']).split()
                hyp_norm = normalize_text(hyp).split()
                d = edit_distance(ref_norm, hyp_norm)
                edits += d
                ref_words_total += len(ref_norm)
                if clip['tech']:
                    tech_edits += d
                    tech_ref_words += len(ref_norm)
                audio_s += clip['duration_s']
                wall_s += elapsed
                if max_rss_kb > peak_rss_kb:
                    peak_rss_kb = max_rss_kb
                if idx % 10 == 0 or idx == len(clips):
                    print(
                        f"  [{model_spec['id']}][{dev}][{lang}] {idx}/{len(clips)} "
                        f"wer={100*edits/max(1,ref_words_total):.1f}% rtf={wall_s/max(0.1,audio_s):.3f} "
                        f"ram={peak_rss_kb/1024:.0f}MiB",
                        flush=True,
                    )
            dev_stats['languages'][lang] = {
                'clips': len(clips),
                'audio_s': round(audio_s, 2),
                'wall_s': round(wall_s, 2),
                'rtf': round(wall_s / audio_s, 4),
                'wer_pct': round(100.0 * edits / ref_words_total, 2),
                'wer_tech_pct': round(100.0 * tech_edits / tech_ref_words, 2) if tech_ref_words else None,
                'edits': edits,
                'ref_words': ref_words_total,
            }
            dev_stats['total_audio_s'] += audio_s
            dev_stats['total_wall_s'] += wall_s
            total_edits += edits
            total_ref_words += ref_words_total
        dev_stats['total_audio_s'] = round(dev_stats['total_audio_s'], 2)
        dev_stats['total_wall_s'] = round(dev_stats['total_wall_s'], 2)
        dev_stats['rtf'] = round(dev_stats['total_wall_s'] / dev_stats['total_audio_s'], 4)
        dev_stats['wer_combined_pct'] = round(100.0 * total_edits / total_ref_words, 2)
        dev_stats['peak_ram_mb'] = round(peak_rss_kb / 1024.0, 1)
        result['runs'][dev] = dev_stats
    return result


def write_outputs(all_results, manifest, hw, threads):
    payload = {
        'benchmark_date': time.strftime('%Y-%m-%d'),
        'hardware': {
            'cpu': hw.cpu,
            'cores': hw.cores,
            'threads_available': hw.threads,
            'threads_used': threads,
            'gpu': hw.gpu,
            'gpu_ready': hw.gpu_ready,
        },
        'dataset': {
            'name': manifest['dataset'],
            'source_url': manifest['source_url'],
            'license': manifest['license'],
            'split': manifest['split'],
            'de_clips': manifest['languages']['de']['clip_count'],
            'de_duration_s': manifest['languages']['de']['total_duration_s'],
            'en_clips': manifest['languages']['en']['clip_count'],
            'en_duration_s': manifest['languages']['en']['total_duration_s'],
            'normalization': manifest['normalization'],
        },
        'models': all_results,
    }
    RESULTS_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    fieldnames = [
        'id', 'name', 'engine', 'in_catalog', 'languages', 'license', 'size_mb',
        'wer_de_pct', 'wer_en_pct', 'wer_combined_pct', 'wer_de_tech_pct', 'wer_en_tech_pct',
        'rtf_cpu', 'rtf_gpu', 'peak_ram_cpu_mb', 'peak_ram_gpu_mb',
    ]
    with open(RESULTS_CSV, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for m in all_results:
            cpu = m['runs'].get('cpu')
            gpu = m['runs'].get('gpu')
            # WER is taken from GPU run if present, else CPU (they should match closely; both are in results.json).
            ref_run = gpu or cpu or {}
            langs = ref_run.get('languages', {})
            writer.writerow({
                'id': m['id'],
                'name': m['name'],
                'engine': m['engine'],
                'in_catalog': m['in_catalog'],
                'languages': '+'.join(m['languages_supported']),
                'license': m['license'],
                'size_mb': m['size_mb'],
                'wer_de_pct': langs.get('de', {}).get('wer_pct', ''),
                'wer_en_pct': langs.get('en', {}).get('wer_pct', ''),
                'wer_combined_pct': ref_run.get('wer_combined_pct', ''),
                'wer_de_tech_pct': langs.get('de', {}).get('wer_tech_pct', ''),
                'wer_en_tech_pct': langs.get('en', {}).get('wer_tech_pct', ''),
                'rtf_cpu': cpu['rtf'] if cpu else '',
                'rtf_gpu': gpu['rtf'] if gpu else '',
                'peak_ram_cpu_mb': cpu['peak_ram_mb'] if cpu else '',
                'peak_ram_gpu_mb': gpu['peak_ram_mb'] if gpu else '',
            })


def main():
    parser = argparse.ArgumentParser(description='Whisptastic STT model benchmark')
    parser.add_argument('--cache-dir', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--prepare', action='store_true', help='Download & extract FLEURS clips')
    parser.add_argument('--download-models', action='store_true', help='Download missing benchmark models')
    parser.add_argument('--run', action='store_true', help='Run benchmark')
    parser.add_argument('--models', nargs='+', help='Subset of model IDs to run')
    parser.add_argument('--devices', nargs='+', choices=['cpu', 'gpu'], default=['gpu', 'cpu'])
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--cpu-limit-clips', type=int, default=0, help='Max clips per language on CPU (0 = all)')
    parser.add_argument('--merge-existing', action='store_true', help='Keep existing model entries in results.json')
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    if args.prepare:
        prepare_audio(manifest, args.cache_dir)
    if args.download_models:
        download_models(args.cache_dir, args.models)
    if args.run:
        hw = backend.detect_hardware()
        gpu_dev = backend.gpu_device()
        print(f'Hardware: {hw.cpu} | GPU: {hw.gpu} (ready={hw.gpu_ready}) | threads={args.threads}', flush=True)
        existing = {}
        if args.merge_existing and RESULTS_JSON.is_file():
            prev = json.loads(RESULTS_JSON.read_text(encoding='utf-8'))
            for m in prev.get('models', []):
                existing[m['id']] = m
        selected = [m for m in BENCH_MODELS if not args.models or m['id'] in args.models]
        for m in selected:
            model_path = locate_model(m, args.cache_dir)
            if model_path is None:
                print(f"SKIP {m['id']}: model file not found ({m['file']})", flush=True)
                continue
            print(f"\n=== Running {m['id']} ({model_path.name}, {model_path.stat().st_size/1048576:.1f} MiB) ===", flush=True)
            res = evaluate_model(
                m, model_path, manifest, args.cache_dir, gpu_dev, args.devices,
                threads=args.threads, cpu_limit_clips=args.cpu_limit_clips,
                prev_result=existing.get(m['id']),
            )
            existing[m['id']] = res
            ordered = [existing[x['id']] for x in BENCH_MODELS if x['id'] in existing]
            write_outputs(ordered, manifest, hw, args.threads)
        print(f'\nWrote {RESULTS_JSON} and {RESULTS_CSV}', flush=True)


if __name__ == '__main__':
    main()
