import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

const MAX_REPLY = 128 * 1024;
const SHORTCUT = 'ctrl+alt+v';
// Interface language: settings.json "ui_language" (auto/de/en), auto follows this process's locale.
const TEXT = {
  en: {
    desc: 'Local dictation as a draft (Ctrl+Alt+V)', help: 'Local dictation in the Whisptastic window · Esc cancels',
    usage: (c) => `Usage: /${c} [de|en|auto]`, busy: 'Dictation needs an idle session.',
    cancelled: 'Dictation cancelled. Nothing inserted.', invalidReply: 'Invalid dictation reply. Nothing inserted.',
    unavailable: 'Dictation window not available.', ended: 'Dictation ended. Nothing inserted.',
    failed: 'Dictation window failed.', empty: 'Invalid or empty dictation. Nothing inserted.',
    changed: 'Session or editor changed. Nothing inserted.', inserted: 'Dictation inserted. Not sent.',
    conflict: (c) => `Shortcut already taken. Use /${c} instead.`,
  },
  de: {
    desc: 'Lokales Diktat als Entwurf (Strg+Alt+V)', help: 'Lokales Diktat im Whisptastic-Fenster · Esc bricht ab',
    usage: (c) => `Verwendung: /${c} [de|en|auto]`, busy: 'Diktat benötigt eine freie Sitzung.',
    cancelled: 'Diktat abgebrochen. Nichts eingefügt.', invalidReply: 'Ungültige Diktat-Antwort. Nichts eingefügt.',
    unavailable: 'Diktatfenster nicht verfügbar.', ended: 'Diktat beendet. Nichts eingefügt.',
    failed: 'Diktatfenster fehlgeschlagen.', empty: 'Ungültiges oder leeres Diktat. Nichts eingefügt.',
    changed: 'Sitzung oder Editor hat sich verändert. Nichts eingefügt.', inserted: 'Diktat eingefügt. Nicht gesendet.',
    conflict: (c) => `Tastenkürzel bereits belegt. Stattdessen /${c} verwenden.`,
  },
};

function uiLanguage() {
  let choice = 'auto';
  try {
    const saved = JSON.parse(readFileSync(join(homedir(), '.config/whisptastic/settings.json'), 'utf8')).ui_language;
    if (saved === 'de' || saved === 'en') choice = saved;
  } catch {}
  if (choice !== 'auto') return choice;
  // Same order as i18n.system_language(): environment, then the Plasma and system locale files.
  const candidates = [process.env.LC_ALL, process.env.LC_MESSAGES, process.env.LANG, process.env.LANGUAGE];
  for (const [file, keys] of [[join(homedir(), '.config/plasma-localerc'), ['LANGUAGE=', 'LANG=']],
    [join(homedir(), '.config/locale.conf'), ['LANG=']], ['/etc/locale.conf', ['LANG=']], ['/etc/default/locale', ['LANG=']]]) {
    try {
      for (const line of readFileSync(file, 'utf8').split('\n').slice(0, 50)) {
        if (keys.some((k) => line.startsWith(k))) candidates.push(line.split('=')[1].trim().replace(/"/g, ''));
      }
    } catch {}
  }
  const locale = candidates.map((v) => (v || '').split(':')[0])
    .find((v) => v && !/^(C|POSIX)([._]|$)/i.test(v)) || '';
  return locale.toLowerCase().startsWith('de') ? 'de' : 'en';
}

const T = () => TEXT[uiLanguage()];

export function registerVoice(pi, host, matchesKey, truncateToWidth, command = 'voice') {
  let cancelActive;
  let disposed = false;
  pi.on('session_shutdown', () => {
    disposed = true;
    cancelActive?.();
  });

  async function dictate(language, ctx) {
    if (disposed || ctx.mode !== 'tui') return;
    if (!['de', 'en', 'auto'].includes(language)) {
      ctx.ui.notify(T().usage(command), 'warning');
      return;
    }
    if (cancelActive || !ctx.isIdle() || ctx.hasPendingMessages()) {
      ctx.ui.notify(T().busy, 'warning');
      return;
    }
    // Preserve an existing draft; don't replace it if an outside action changed it.
    const draft = ctx.ui.getEditorText();
    const session = ctx.sessionManager.getSessionId();
    const leaf = ctx.sessionManager.getLeafId();
    const reply = await ctx.ui.custom((_tui, _theme, _keys, done) => {
      const home = homedir();
      const env = { HOME: home, PATH: '/usr/bin', LANG: 'C.UTF-8',
        XDG_RUNTIME_DIR: process.env.XDG_RUNTIME_DIR, WAYLAND_DISPLAY: process.env.WAYLAND_DISPLAY,
        XDG_ACTIVATION_TOKEN: process.env.XDG_ACTIVATION_TOKEN };
      const child = spawn(join(home, '.local/bin/whisptastic'), ['--host', host, '--language', language], {
        cwd: '/', env, stdio: ['pipe', 'pipe', 'ignore'],
      });
      let finished = false;
      let rejected;
      let killTimer;
      let bytes = 0;
      const chunks = [];
      const finish = (result) => {
        if (finished) return;
        finished = true;
        clearTimeout(killTimer);
        cancelActive = undefined;
        child.stdin.destroy();
        chunks.length = 0;
        done(result);
      };
      const reject = (notice) => {
        if (rejected || finished) return;
        rejected = { notice };
        child.stdin.destroy();
        child.kill();
        killTimer = setTimeout(() => child.kill('SIGKILL'), 1200);
        killTimer.unref();
      };
      cancelActive = () => reject(T().cancelled);
      child.stdin.on('error', () => {});
      child.stdout.on('data', (chunk) => {
        if (finished || rejected) return;
        bytes += chunk.length;
        if (bytes > MAX_REPLY) reject(T().invalidReply);
        else chunks.push(chunk);
      });
      child.once('error', () => reject(T().unavailable));
      child.once('close', (code) => {
        if (finished) return;
        if (rejected) return finish(rejected);
        if (code !== 0) return finish({ notice: code === 1 ? T().ended : T().failed });
        try {
          const { version, text } = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks)));
          if (version !== 1 || typeof text !== 'string' || !text.trim() ||
              /[\p{Cc}\p{Cf}]/u.test(text) || /^[\s]*[!/#]/u.test(text)) throw new Error();
          finish({ text });
        } catch {
          finish({ notice: T().empty });
        }
      });
      return {
        render: (width) => [truncateToWidth(T().help, width)],
        handleInput: (key) => {
          if (matchesKey(key, 'escape') || matchesKey(key, 'ctrl+c')) cancelActive?.();
        },
        invalidate() {},
        dispose() { if (!finished) cancelActive?.(); },
      };
    });

    if (disposed || !reply) return;
    if ('notice' in reply) return ctx.ui.notify(reply.notice, 'info');
    if (ctx.sessionManager.getSessionId() !== session || ctx.sessionManager.getLeafId() !== leaf ||
        !ctx.isIdle() || ctx.hasPendingMessages() || ctx.ui.getEditorText() !== draft) {
      ctx.ui.notify(T().changed, 'warning');
      return;
    }
    ctx.ui.setEditorText(draft.trim() ? `${draft}\n\n${reply.text}` : reply.text); // Never submit or synthesize keys.
    ctx.ui.notify(T().inserted, 'info');
  }

  pi.registerCommand(command, { description: T().desc, handler: (args, ctx) => dictate(args.trim() || 'auto', ctx) });
  pi.registerShortcut(SHORTCUT, {
    description: T().desc,
    handler: (ctx) => {
      if (pi.getShortcutConflict?.(SHORTCUT)) {
        ctx.ui.notify(T().conflict(command), 'warning');
        return;
      }
      return dictate('auto', ctx);
    },
  });
}
