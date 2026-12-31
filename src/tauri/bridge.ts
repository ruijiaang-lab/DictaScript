/**
 * DictaScript（Tauri 2 + tauri-plugin-py-runtime）兼容层。
 *
 * 目的：让现有 React 编辑器（原本只认 window.electronAPI）在 Tauri 壳里直接跑起来。
 *  - window.electronAPI：旧 IPC 的兼容实现。文件/系统/对话框/键鼠/窗口/截图走 Python 后端；
 *    浏览器、邮件、数据库、Office、Python、定时任务、机器人导出等 P2 功能返回明确的「迁移中」错误，
 *    不再假装成功，也不抛不可读的 TypeError。
 *  - window.rpaNext：新能力（UIA 元素自动化、窗口、全局录制、AI），供新组件与编辑器 AI 助手使用。
 *
 * 在非 Tauri 环境（例如纯浏览器预览）里调用 installTauriBridge() 是空操作。
 */
import { isTauriRuntime } from '../utils/runtime';
import { prepareDesktopDrag } from '../utils/desktop-drag';

let installed = false;
let seq = 0;

function makePy() {
  const core = (window as any).__TAURI__?.core;
  return async function py<T = any>(cmd: string, args: Record<string, any> = {}, opts: { timeoutMs?: number } = {}): Promise<T> {
    if (!core?.invoke) throw new Error('当前不在 Tauri 运行环境中');
    const callId = `ed-${Date.now().toString(36)}-${(seq++).toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
    const headers: Record<string, string> = { 'x-py-cmd': cmd, 'x-py-call-id': callId };
    if (opts.timeoutMs != null) headers['x-py-timeout-ms'] = String(opts.timeoutMs);
    try {
      return (await core.invoke('plugin:py-runtime|invoke', args, { headers })) as T;
    } catch (err: any) {
      // py-runtime 的 TauriError 以 {code,message,data} 形式被 reject；统一成普通 Error 让现有 catch 逻辑好读
      if (err && typeof err === 'object' && 'message' in err) {
        const e = new Error(String(err.message));
        (e as any).code = err.code;
        (e as any).data = err.data;
        throw e;
      }
      throw new Error(String(err));
    }
  };
}

export function installTauriBridge(): void {
  if (installed || !isTauriRuntime()) return;
  installed = true;
  const core = (window as any).__TAURI__.core;
  const py = makePy();
  const native = (cmd: string, args?: Record<string, any>) => core.invoke(cmd, args);

  // ---------------- 旧 IPC 兼容层 ----------------
  // 浏览器事件：Python 后端把 page-opened / screenshot / action 等记进事件队列，这里轮询并派发给旧监听器
  const browserListeners: Record<string, Set<(d: any) => void>> = {
    screenshot: new Set(), pageOpened: new Set(), pageClosed: new Set(),
    action: new Set(), titleChanged: new Set(), activeChanged: new Set(),
  };
  const EVT_MAP: Record<string, string> = {
    screenshot: 'screenshot', 'page-opened': 'pageOpened', 'page-closed': 'pageClosed',
    action: 'action', 'title-changed': 'titleChanged', 'active-changed': 'activeChanged',
  };
  let evtSince = 0;
  let evtTimer: any = null;
  let evtBusy = false;
  const pollBrowserEvents = async () => {
    if (evtBusy) return;
    evtBusy = true;
    try {
      const r: any = await py('browser.pollEvents', { since: evtSince });
      if (Number(r?.nextSince) < evtSince) evtSince = 0;
      evtSince = Number(r?.nextSince) || evtSince;
      for (const ev of r?.events || []) {
        const set = browserListeners[EVT_MAP[ev?.type]];
        if (!set) continue;
        set.forEach((cb) => { try { cb(ev.data); } catch { /* 页面监听器异常不影响轮询 */ } });
      }
    } catch { /* 后端还没 ready 时静默重试 */ } finally {
      evtBusy = false;
    }
  };
  const addBrowserListener = (name: string, cb: (d: any) => void) => {
    browserListeners[name].add(cb);
    if (!evtTimer) {
      evtTimer = window.setInterval(pollBrowserEvents, 450);
      void pollBrowserEvents();
    }
    return () => { browserListeners[name].delete(cb); };
  };

  // 定时任务事件：后端排队运行请求/任务更新/收尾日志，这里轮询后派发；
  // 主编辑器的 SchedulerRunner 负责真正执行流程，运行器只负责调度与日志归档。
  const schedulerListeners: Record<string, Set<(d: any) => void>> = { updated: new Set(), run: new Set() };
  const logListeners = new Set<(line: string) => void>();
  let schedSince = 0;
  let schedTimer: any = null;
  let schedBusy = false;
  const pollSchedulerEvents = async () => {
    if (schedBusy) return;
    schedBusy = true;
    try {
      const r: any = await py('scheduler.pollEvents', { since: schedSince });
      const next = Number(r?.nextSince) || 0;
      if (next < schedSince) schedSince = 0;
      schedSince = next;
      for (const ev of r?.events || []) {
        if (ev?.type === 'updated') {
          schedulerListeners.updated.forEach((cb) => { try { cb(ev.data); } catch { /* 忽略界面监听器异常 */ } });
        } else if (ev?.type === 'run') {
          schedulerListeners.run.forEach((cb) => { try { cb(ev.data); } catch { /* 忽略 */ } });
        } else if (ev?.type === 'workflow-log') {
          const msg = String(ev?.data?.message || '');
          if (msg) logListeners.forEach((cb) => { try { cb(msg); } catch { /* 忽略 */ } });
        }
      }
    } catch { /* 后端还没 ready 时静默重试 */ } finally {
      schedBusy = false;
    }
  };
  const addSchedulerListener = (name: string, cb: (d: any) => void) => {
    schedulerListeners[name].add(cb);
    if (!schedTimer) {
      schedTimer = window.setInterval(pollSchedulerEvents, 500);
      void pollSchedulerEvents();
    }
    return () => { schedulerListeners[name].delete(cb); };
  };

  // 机器人运行模式（便携 EXE / --run-robot）：由 Rust 壳读取 robot.json / 命令行参数。
  let runnerModeCache: boolean | null = null;
  let runnerInfoCache: any = null;
  let runnerInfoLoaded = false;
  let robotStartLogged = false;
  const getRunnerMode = async (): Promise<boolean> => {
    if (runnerModeCache !== null) return runnerModeCache;
    try {
      runnerModeCache = !!(await native('runner_mode'));
    } catch {
      runnerModeCache = false;
    }
    return runnerModeCache;
  };
  const getRunnerInfo = async (): Promise<any> => {
    if (runnerInfoLoaded) return runnerInfoCache;
    const info = await native('runner_info');
    runnerInfoCache = info;
    runnerInfoLoaded = true;
    return info;
  };

  const browser: any = {
    open: (url: string, kind?: string, opts?: any) => py('browser.open', {
      url,
      kind: kind === 'chrome' || kind === 'edge' ? kind : 'internal',
      headless: opts?.headless === true,
      timeout: Number(opts?.timeout) || 30,
      newTab: opts?.newTab !== false,
    }, { timeoutMs: Math.max(90000, (Number(opts?.timeout) || 30) * 1000 + 30000) }),
    navigate: (pageId: string, url: string, waitUntil?: string) => py('browser.navigate', { pageId, url, waitUntil: waitUntil || 'load' }, { timeoutMs: 90000 }),
    click: (pageId: string, selector: string, clickType?: string, selectorType?: string, index?: number, frameSel?: string) =>
      py('browser.click', { pageId, selector, clickType: clickType || 'click', selectorType: selectorType || 'css', index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: 60000 }),
    type: (pageId: string, selector: string, text: string, delay?: number, selectorType?: string, clearFirst?: boolean, index?: number, frameSel?: string) =>
      py('browser.type', { pageId, selector, text: text ?? '', delay: Number(delay) || 0, selectorType: selectorType || 'css', clearFirst: clearFirst !== false, index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: 90000 }),
    extract: (pageId: string, selector: string, attribute?: string, selectorType?: string, extractAll?: boolean, index?: number, frameSel?: string) =>
      py('browser.extract', { pageId, selector, attribute: attribute || 'text', selectorType: selectorType || 'css', extractAll: extractAll === true, index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: 60000 }),
    executeJs: (pageId: string, code: string) => py('browser.executeJs', { pageId, code: String(code ?? '') }, { timeoutMs: 60000 }),
    selectOption: (pageId: string, selector: string, selectBy?: string, value?: string, selectorType?: string, index?: number, frameSel?: string) =>
      py('browser.selectOption', { pageId, selector, selectBy: selectBy || 'value', value: String(value ?? ''), selectorType: selectorType || 'css', index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: 60000 }),
    screenshot: (pageId: string, opts?: any) =>
      py('browser.screenshot', { pageId, fullPage: opts?.fullPage === true, selector: opts?.selector || '', index: opts?.index ?? 1, frameSelector: opts?.frameSelector || '' }, { timeoutMs: 60000 }),
    waitForElement: (pageId: string, selector: string, timeout?: number, selectorType?: string, waitType?: string, index?: number, frameSel?: string) =>
      py('browser.waitForElement', { pageId, selector, timeout: Number(timeout) || 10000, selectorType: selectorType || 'css', waitType: waitType || 'visible', index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: Math.min(300000, (Number(timeout) || 10000) + 30000) }),
    elementState: (pageId: string, selector: string, selectorType?: string, index?: number, frameSel?: string) =>
      py('browser.elementState', { pageId, selector, selectorType: selectorType || 'css', index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: 60000 }),
    startPick: (pageId: string) => py('browser.startPick', { pageId }, { timeoutMs: 150000 }),
    // 外部浏览器（Edge/Chrome，独立登录态配置目录）拾取：打开/复用真实浏览器并注入页内拾取器
    externalPick: (opts?: any) => py('browser.externalPick', {
      url: String(opts?.url ?? ''),
      kind: opts?.kind || '',
      timeoutSec: Number(opts?.timeoutSec) || 180,
      headless: false,
    }, { timeoutMs: 240000 }),
    externalStatus: () => py('browser.externalStatus', {}, { timeoutMs: 30000 }),
    hover: (pageId: string, selector: string, selectorType?: string, index?: number, frameSel?: string) =>
      py('browser.hover', { pageId, selector, selectorType: selectorType || 'css', index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: 60000 }),
    drag: (pageId: string, source: string, target: string, selectorType?: string, sourceIndex?: number, targetIndex?: number, frameSel?: string) =>
      py('browser.drag', { pageId, source, target, selectorType: selectorType || 'css', sourceIndex: sourceIndex ?? 1, targetIndex: targetIndex ?? 1, frameSel: frameSel || '' }, { timeoutMs: 90000 }),
    upload: (pageId: string, selector: string, filePaths: string, selectorType?: string, index?: number, frameSel?: string) =>
      py('browser.upload', { pageId, selector, filePaths: filePaths ?? '', selectorType: selectorType || 'css', index: index ?? 1, frameSel: frameSel || '' }, { timeoutMs: 60000 }),
    download: (pageId: string, opts: any) =>
      py('browser.download', {
        pageId,
        triggerSelector: opts?.triggerSelector || '',
        triggerSelectorType: opts?.triggerSelectorType || 'css',
        triggerIndex: opts?.triggerIndex ?? 1,
        frameSel: opts?.frameSel || '',
        savePath: opts?.savePath || '',
        timeoutSec: Number(opts?.timeoutSec) || 120,
      }, { timeoutMs: Math.min(300000, (Number(opts?.timeoutSec) || 120) * 1000 + 30000) }),
    handleDialog: (pageId: string, action?: string, promptText?: string, timeout?: number) =>
      py('browser.handleDialog', { pageId, action: action || 'accept', promptText: promptText ?? '', timeout: Number(timeout) || 5000 }, { timeoutMs: Math.min(300000, (Number(timeout) || 5000) + 30000) }),
    waitForLoad: (pageId: string, state?: string, timeout?: number) =>
      py('browser.waitForLoad', { pageId, state: state || 'load', timeout: Number(timeout) || 30000 }, { timeoutMs: Math.min(300000, (Number(timeout) || 30000) + 30000) }),
    scroll: (pageId: string, direction: string, amount?: number) => py('browser.scroll', { pageId, direction: direction || 'down', amount: Number(amount) || 3 }, { timeoutMs: 60000 }),
    getHtml: (pageId: string) => py('browser.getHtml', { pageId }, { timeoutMs: 60000 }),
    getLinks: (pageId: string) => py('browser.getLinks', { pageId }, { timeoutMs: 60000 }),
    getFormFields: (pageId: string) => py('browser.getFormFields', { pageId }, { timeoutMs: 60000 }),
    close: (pageId: string) => py('browser.close', { pageId }),
    closeAll: () => py('browser.closeAll', {}),
    getPages: () => py('browser.getPages', {}),
    setActive: (pageId: string) => py('browser.setActive', { pageId }),
    getActivePage: () => py('browser.getActivePage', {}),
    status: () => py('browser.status', {}),
    onScreenshot: (cb: (d: any) => void) => addBrowserListener('screenshot', cb),
    onPageOpened: (cb: (d: any) => void) => addBrowserListener('pageOpened', cb),
    onPageClosed: (cb: (d: any) => void) => addBrowserListener('pageClosed', cb),
    onAction: (cb: (d: any) => void) => addBrowserListener('action', cb),
    onTitleChanged: (cb: (d: any) => void) => addBrowserListener('titleChanged', cb),
    onActiveChanged: (cb: (d: any) => void) => addBrowserListener('activeChanged', cb),
  };

  const p2 = (what: string) => () => Promise.reject(new Error(`${what}将在下一阶段（P2）迁移到 DictaScript`));

  const electronAPI: any = {
    // 窗口控制（Rust 命令）
    minimize: () => native('app_minimize'),
    maximize: () => native('app_maximize'),
    close: () => native('app_close'),
    restore: () => native('app_restore'),

    // 对话框
    openFile: () => py('dialog.openFile', {}),
    saveFile: (defaultName?: string) => py('dialog.saveFile', { defaultName: defaultName || 'workflow.json' }),
    showMessage: (opts: any) => py('dialog.message', { type: opts?.type || 'info', title: opts?.title || '提示', message: opts?.message || '' }),
    // A confirm dialog is often used for "finish login/verification, then click OK".
    // The default 30s py-runtime timeout kills the dialog while the user is still
    // typing a password / scanning a QR code. 5 min is the plugin's max per-call
    // (10x the default 30s invoke timeout).
    showConfirm: async (opts: any) => !!(await py('dialog.confirm', { title: opts?.title || '请确认', message: opts?.message || '' }, { timeoutMs: 300000 })),
    selectPath: (opts: any) => py('dialog.selectPath', { mode: opts?.mode || 'openFile', title: opts?.title || '请选择', filters: opts?.filters || [], defaultPath: opts?.defaultPath || '' }),

    // 文件读写 / 文件操作
    readFile: (filePath: string, encoding?: string) => py('fs.readFile', { path: filePath, encoding: encoding || 'utf-8' }),
    writeFile: (filePath: string, content: string, opts?: { encoding?: string; mode?: string }) =>
      py('fs.writeFile', { path: filePath, content: content ?? '', encoding: opts?.encoding || 'utf-8', mode: opts?.mode || 'overwrite' }),
    fsExists: (target: string) => py('fs.exists', { path: target }),
    fsCopy: (source: string, target: string, overwrite?: boolean) => py('fs.copy', { source, target, overwrite: overwrite !== false }),
    fsMove: (source: string, target: string, overwrite?: boolean) => py('fs.move', { source, target, overwrite: overwrite !== false }),
    fsDelete: (target: string, useTrash?: boolean) => py('fs.delete', { path: target, useTrash: !!useTrash }),
    fsMkdir: (dir: string, recursive?: boolean) => py('fs.mkdir', { path: dir, recursive: recursive !== false }),
    fsList: (dir: string, opts?: { filter?: string; recursive?: boolean }) => py('fs.list', { path: dir, filter: opts?.filter || '', recursive: !!opts?.recursive }),
    fsPath: (operation: string, path1: string, path2?: string) => py('fs.path', { operation, path1: path1 ?? '', path2: path2 ?? '' }),

    // 剪贴板 / 命令行 / 系统信息
    clipboardRead: () => py('system.clipboardRead', {}),
    clipboardWrite: (text: string) => py('system.clipboardWrite', { text: text ?? '' }),
    runSystemCommand: (command: string, workDir?: string, timeoutSec?: number) => py('system.runCommand', { command, workDir: workDir || '', timeoutSec: Number(timeoutSec) || 30 }),
    getSystemInfo: () => py('system.info', {}),
    notify: (opts: any) => py('system.notify', { title: opts?.title || 'DictaScript', message: opts?.message || '' }, { timeoutMs: 30000 }),

    // 键鼠 / 窗口 / 截图（旧「鼠标键盘」组件）
    desktopClick: (opts: any) => py('desktop.click', {
      x: Number(opts?.x) || 0,
      y: Number(opts?.y) || 0,
      button: opts?.button || 'left',
      clickType: opts?.clickType || 'click',
      clickCount: Math.max(1, Number(opts?.clickCount) || 1),
      duration: Math.max(0, Number(opts?.duration) || 0),
    }),
    desktopDrag: async (opts: any) => {
      const drag = prepareDesktopDrag({
        ...opts,
        x: opts?.x1 === undefined ? opts?.x : opts.x1,
        y: opts?.y1 === undefined ? opts?.y : opts.y1,
        duration: opts?.durationMs ?? opts?.duration,
      });
      if (!drag.success) return drag;
      const { x, y, ...rest } = drag.options;
      return py('desktop.drag', { x1: x, y1: y, ...rest });
    },
    desktopKeys: (text: string) => py('desktop.keys', { text: String(text ?? '') }),
    desktopHotkey: (keys: string) => py('desktop.hotkey', { keys: String(keys ?? '') }),
    desktopScroll: (opts: any) => py('desktop.scroll', { x: Number(opts?.x) || 0, y: Number(opts?.y) || 0, direction: opts?.direction || 'down', amount: Number(opts?.amount) || 3 }),
    desktopWindow: (opts: any) => py('desktop.window', { action: opts?.action || 'maximize', title: opts?.title || '' }),
    screenshot: () => py('desktop.screenshot', {}),

    // 运行器 / 日志：编辑器日志由前端 store 管理；定时任务的收尾提示经 scheduler 事件派发到 onLog
    runWorkflow: async () => ({ success: true }),
    stopWorkflow: async () => ({ success: true }),
    onLog: (cb: (line: string) => void) => {
      if (typeof cb === 'function') logListeners.add(cb);
      return () => { if (typeof cb === 'function') logListeners.delete(cb); };
    },
    // 外部浏览器拾取结果直接由 browser.externalPick 返回，不走旧插件事件通道
    onExtensionPick: () => () => {},
    onExtensionAutoCleanup: () => () => {},

    // 浏览器（Playwright Python 后端；外部系统 Edge/Chrome 用独立登录态配置目录，页内拾取器直接注入）
    browser,
    // Next 版不用浏览器扩展：外部浏览器由 Playwright 直接驱动；以下接口保留为等价实现/说明
    installBrowserExtension: async () => ({
      success: true,
      steps: [{ name: '无需安装浏览器插件', ok: true, detail: 'Next 版直接驱动系统 Edge/Chrome（独立登录态配置目录）并把拾取器注入页面，不需要安装扩展或改注册表' }],
    }),
    uninstallBrowserExtension: async () => ({ success: true }),
    diagnoseBrowserExtension: async () => {
      try {
        const st: any = await py('browser.externalStatus', {}, { timeoutMs: 30000 });
        const edge = !!st?.browsers?.edge;
        const chrome = !!st?.browsers?.chrome;
        const steps = [
          { name: '系统浏览器', ok: edge || chrome, detail: [edge ? `Edge: ${st.browsers.edge}` : '', chrome ? `Chrome: ${st.browsers.chrome}` : ''].filter(Boolean).join('；') || '未找到 Edge / Chrome（仍可用内置浏览器）' },
          { name: '登录态配置目录', ok: true, detail: `Edge: ${st?.profiles?.edge || '-'}；Chrome: ${st?.profiles?.chrome || '-'}` },
          { name: '拾取方式', ok: true, detail: '不需要浏览器扩展：外部浏览器窗口里直接注入页内拾取器（与内置浏览器同一套智能定位器）' },
          { name: '内置浏览器', ok: true, detail: '仍可用内置 Chromium + 「桌内拾取」；外部浏览器不可用时自动回退' },
        ];
        return { success: edge || chrome, steps, actionNeeded: { type: 'none', browsers: [] }, external: st };
      } catch (e: any) {
        return { success: false, steps: [{ name: '检查失败', ok: false, detail: String(e?.message || e) }], actionNeeded: { type: 'none', browsers: [] } };
      }
    },
    openExtensionsPage: async () => ({ success: false, error: 'Next 版不使用浏览器扩展：外部浏览器由应用直接驱动，不需要打开扩展页' }),
    launchBrowserWithExtension: async (kind?: string) => {
      const k = kind === 'edge' ? 'edge' : kind === 'chrome' ? 'chrome' : 'internal';
      const label = k === 'edge' ? 'Edge' : k === 'chrome' ? 'Chrome' : '内置 Chromium';
      try {
        const startHtml = `<!doctype html><html><head><meta charset="utf-8"><title>DictaScript 外部浏览器</title></head>`
          + `<body style="font-family:'Segoe UI','Microsoft YaHei',sans-serif;padding:40px;line-height:1.9;color:#222">`
          + `<h2>🧭 DictaScript 外部浏览器（${label}）</h2>`
          + `<p>这是一个由 DictaScript 接管的真实 ${label} 窗口，<b>登录状态保存在独立配置目录</b>（picker-profile-${k === 'internal' ? 'chromium' : k}）里，登录一次以后可复用。</p>`
          + `<ol><li>在这个窗口里打开目标网页并登录；</li><li>回到 DictaScript →「元素拾取」→ 点「外部浏览器拾取」，鼠标移到元素上出现高亮后单击即可（Esc 取消）；</li><li>该标签页也会出现在网页对象列表里，可直接用于点击/输入/提取等浏览器组件。</li></ol>`
          + `<p style="color:#888">提示：不用关闭这个窗口；DictaScript 会一直复用它（及其登录态）。</p></body></html>`;
        const startUrl = k === 'internal' ? 'about:blank' : 'data:text/html;charset=utf-8,' + encodeURIComponent(startHtml);
        const r = await browser.open(startUrl, k, { headless: false, timeout: 30, newTab: true });
        return {
          success: true,
          steps: [
            { name: k === 'internal' ? '已启动内置浏览器（Playwright 驱动）' : `已启动外部 ${label}（独立登录态配置目录）`, ok: true, detail: r?.kind || k },
            { name: '如何拾取', ok: true, detail: k === 'internal' ? '打开「元素拾取」弹窗 → 选择这个页面 → 点「桌内拾取」，在网页里单击目标元素即可' : '在外部浏览器打开目标网页并登录 → 「元素拾取」弹窗点「外部浏览器拾取」（或选中该页面后点「桌内拾取」）' },
          ],
        };
      } catch (e: any) {
        return { success: false, steps: [{ name: `启动 ${label} 失败`, ok: false, detail: e?.message || String(e) }], error: e?.message || String(e) };
      }
    },
    startExtensionPick: async () => ({ ok: false, error: 'Next 版请使用「外部浏览器拾取」' }),
    pickReady: async () => ({ ok: false, error: 'Next 版请使用「外部浏览器拾取」' }),
    getExtensionStatus: async () => {
      try {
        const st: any = await py('browser.externalStatus', {}, { timeoutMs: 30000 });
        return {
          running: !!st?.running,
          connected: false,
          migrated: true,
          mode: 'external',
          clients: [],
          browsers: st?.browsers || {},
          profiles: st?.profiles || {},
          message: 'Next 版使用外部浏览器（Edge/Chrome）+ 独立登录态配置目录，无需安装浏览器插件',
        };
      } catch {
        return { running: false, connected: false, migrated: true, mode: 'external', clients: [], browsers: {}, profiles: {}, message: 'Next 版使用外部浏览器 + 登录态配置目录，无需安装浏览器插件' };
      }
    },

    // 进程管理（PowerShell Start-Process / Get-Process / Stop-Process，与旧版同语义）
    process: {
      start: (opts: any) => py('process.start', {
        filePath: opts?.filePath || '',
        args: opts?.args ?? '',
        workDir: opts?.workDir || '',
        waitForExit: opts?.waitForExit === true,
        windowStyle: opts?.windowStyle || 'normal',
      }, { timeoutMs: opts?.waitForExit ? 295000 : 60000 }),
      kill: (target: string) => py('process.kill', { target: String(target ?? '') }, { timeoutMs: 60000 }),
      list: (nameFilter?: string) => py('process.list', { nameFilter: nameFilter || '' }, { timeoutMs: 60000 }),
    },
    // Python 组件（探测解释器 / 运行脚本 / pip / 模块目录）
    python: {
      detect: (opts?: any) => py('python.detect', {
        interpreter: opts?.interpreter || 'auto',
        interpreterPath: opts?.interpreterPath || '',
        refresh: !!opts?.refresh,
      }, { timeoutMs: 60000 }),
      run: (opts: any) => {
        const timeoutMs = Math.min(295000, Math.max(30000, (Number(opts?.timeoutSec) || 300) * 1000 + 15000));
        return py('python.run', {
          interpreter: opts?.interpreter || 'auto',
          interpreterPath: opts?.interpreterPath || '',
          refreshInterpreter: !!opts?.refreshInterpreter,
          source: opts?.source === 'code' ? 'code' : 'script',
          scriptPath: opts?.scriptPath || '',
          code: opts?.code || '',
          args: opts?.args ?? '',
          workDir: opts?.workDir || '',
          moduleDirs: opts?.moduleDirs ?? '',
          stdin: opts?.stdin,
          timeoutSec: Number(opts?.timeoutSec ?? 300),
        }, { timeoutMs });
      },
      pipInstall: (opts: any) => {
        const timeoutMs = Math.min(295000, Math.max(30000, (Number(opts?.timeoutSec) || 600) * 1000 + 15000));
        return py('python.pipInstall', {
          interpreter: opts?.interpreter || 'auto',
          interpreterPath: opts?.interpreterPath || '',
          packages: opts?.packages || [],
          requirements: opts?.requirements || '',
          upgrade: !!opts?.upgrade,
          userSite: !!opts?.userSite,
          mirrorUrl: opts?.mirrorUrl || '',
          timeoutSec: Number(opts?.timeoutSec ?? 600),
        }, { timeoutMs });
      },
      listPackages: (opts?: any) => py('python.pipList', {
        interpreter: opts?.interpreter || 'auto',
        interpreterPath: opts?.interpreterPath || '',
      }, { timeoutMs: 150000 }),
      pipUninstall: (opts: any) => {
        const timeoutMs = Math.min(295000, Math.max(30000, (Number(opts?.timeoutSec) || 300) * 1000 + 15000));
        return py('python.pipUninstall', {
          interpreter: opts?.interpreter || 'auto',
          interpreterPath: opts?.interpreterPath || '',
          packages: opts?.packages || [],
          requirements: opts?.requirements || '',
          timeoutSec: Number(opts?.timeoutSec ?? 300),
        }, { timeoutMs });
      },
      modulesDir: () => py('python.modulesDir', {}),
      openModulesDir: () => py('python.openModulesDir', {}),
    },
    // 失败自动截图（排障留证）
    flow: {
      errorScreenshot: (nodeLabel?: string) => py('flow.errorScreenshot', { nodeLabel: nodeLabel || '' }, { timeoutMs: 30000 }),
      openErrorScreenshots: () => py('flow.openErrorScreenshots', {}, { timeoutMs: 30000 }),
    },
    // 邮件（标准库 smtplib / imaplib；release 运行时无需额外依赖）
    mail: {
      send: (opts: any) => py('mail.send', { opts: opts || {} }, { timeoutMs: Math.min(295000, Math.max(30000, (Number(opts?.timeoutSec) || 30) * 1000 + 20000)) }),
      receive: (opts: any) => py('mail.receive', { opts: opts || {} }, { timeoutMs: Math.min(295000, Math.max(30000, (Number(opts?.timeoutSec) || 30) * 1000 + 20000)) }),
      attachments: (opts: any) => py('mail.attachments', { opts: opts || {} }, { timeoutMs: Math.min(295000, Math.max(30000, (Number(opts?.timeoutSec) || 30) * 1000 + 20000)) }),
    },
    // 数据库（sqlite 标准库；mysql=pymysql / postgres=pg8000 / mssql=python-tds，均纯 Python 驱动）
    db: {
      connect: (opts: any) => py('db.connect', { config: opts || {} }, { timeoutMs: Math.min(295000, Math.max(30000, (Number(opts?.timeoutSec) || 15) * 1000 + 20000)) }),
      query: (handle: string, sqlText: string, params?: any[]) => py('db.query', { handle: String(handle ?? ''), sqlText: String(sqlText ?? ''), params: Array.isArray(params) ? params : [] }, { timeoutMs: 120000 }),
      close: (handle: string) => py('db.close', { handle: String(handle ?? '') }, { timeoutMs: 30000 }),
    },
    // 办公文档（pypdf + python-docx；Word→PDF 走本机 Word COM）
    office: {
      pdfExtractText: (filePath: string) => py('pdf.extractText', { filePath: String(filePath ?? '') }, { timeoutMs: 120000 }),
      pdfMerge: (paths: any, outPath: string) => py('pdf.merge', {
        paths: Array.isArray(paths) ? paths.join('\n') : String(paths ?? ''),
        outPath: String(outPath ?? ''),
      }, { timeoutMs: 180000 }),
      pdfSplit: (filePath: string, outDir: string, mode?: string, range?: string) => py('pdf.split', {
        filePath: String(filePath ?? ''), outDir: String(outDir ?? ''), mode: mode || 'each', range: range || '',
      }, { timeoutMs: 180000 }),
      wordExtractText: (filePath: string, format?: string) => py('word.extractText', {
        filePath: String(filePath ?? ''), format: format || 'text',
      }, { timeoutMs: 120000 }),
      wordCreate: (filePath: string, content: string, title?: string) => py('word.create', {
        filePath: String(filePath ?? ''), content: String(content ?? ''), title: title || '',
      }, { timeoutMs: 120000 }),
      wordToPdf: (filePath: string, outPath?: string) => py('word.toPdf', {
        filePath: String(filePath ?? ''), outPath: outPath || '',
      }, { timeoutMs: 150000 }),
    },
    // 定时任务（Python 调度器 + 主窗口 SchedulerRunner；日志/重试/停用与旧版同规则）
    scheduler: {
      list: () => py('scheduler.list', {}, { timeoutMs: 30000 }),
      create: (task: any) => py('scheduler.create', { task: task || {} }, { timeoutMs: 30000 }),
      update: (id: string, patch: any) => py('scheduler.update', { id: String(id ?? ''), patch: patch || {} }, { timeoutMs: 30000 }),
      remove: (id: string) => py('scheduler.remove', { id: String(id ?? '') }, { timeoutMs: 30000 }),
      toggle: (id: string, enabled: boolean) => py('scheduler.toggle', { id: String(id ?? ''), enabled: !!enabled }, { timeoutMs: 30000 }),
      runNow: (id: string) => py('scheduler.runNow', { id: String(id ?? '') }, { timeoutMs: 60000 }),
      logs: (id: string) => py('scheduler.logs', { id: String(id ?? '') }, { timeoutMs: 30000 }),
      readLog: (file: string) => py('scheduler.readLog', { file: String(file ?? '') }, { timeoutMs: 30000 }),
      clearLogs: (id: string) => py('scheduler.clearLogs', { id: String(id ?? '') }, { timeoutMs: 30000 }),
      revealLogs: (id: string) => py('scheduler.revealLogs', { id: String(id ?? '') }, { timeoutMs: 30000 }),
      status: () => py('scheduler.status', {}, { timeoutMs: 30000 }),
      onUpdated: (cb: (tasks: any[]) => void) => addSchedulerListener('updated', cb),
      onRun: (cb: (ev: any) => void) => addSchedulerListener('run', cb),
      runSource: (runId: string) => py('scheduler.runSource', { runId: String(runId ?? '') }, { timeoutMs: 30000 }),
      runLog: (runId: string, line: string) => py('scheduler.runLog', { runId: String(runId ?? ''), line: String(line ?? '') }, { timeoutMs: 30000 }),
      runFinished: (runId: string, success: boolean, message?: string) => py('scheduler.runFinished', {
        runId: String(runId ?? ''), success: !!success, message: message || '',
      }, { timeoutMs: 30000 }),
    },
    // 机器人运行器（导出的便携 EXE / --run-robot）：source/log/finished 由 Rust 壳读写 robot.log
    runner: {
      source: async () => {
        const info = await getRunnerInfo().catch((err: any) => {
          throw new Error(String(err?.message || err));
        });
        if (!info || info.mode !== 'robot') return null;
        if (!robotStartLogged) {
          robotStartLogged = true;
          void native('robot_log', { opts: { line: `[info] DictaScript v${info.appVersion} 机器人「${info.title}」开始运行` } }).catch(() => {});
        }
        return {
          kind: 'robot',
          title: info.title,
          workflowJson: info.workflowJson,
          autoClose: !!info.autoClose,
          appVersion: info.appVersion,
        };
      },
      log: (line: string) => native('robot_log', { opts: { line: String(line ?? '') } }).catch(() => {}),
      finished: async (ok: boolean, message?: string) => {
        try {
          await native('robot_finished', { opts: { success: !!ok, message: String(message ?? '') } });
        } catch { /* 运行器收尾失败不影响窗口状态 */ }
      },
    },
    // 导出便携机器人：Rust 壳复制当前程序目录（同盘硬链接）+ 写 robot.json；parentDir 不传时弹目录选择框
    robot: {
      exportTo: async (name: string, workflow: any, parentDir?: string) => {
        try {
          const paths: any = await native('app_paths').catch(() => null);
          let parent = String(parentDir || '').trim();
          if (!parent) {
            const picked: any = await py('dialog.selectPath', {
              mode: 'openFolder',
              title: '选择导出位置（将在其中新建机器人文件夹）',
              filters: [],
              defaultPath: paths?.parentDir || '',
            }, { timeoutMs: 300000 });
            if (!picked || picked.canceled || !Array.isArray(picked.paths) || !picked.paths.length) {
              return { ok: false, canceled: true };
            }
            parent = String(picked.paths[0] || '');
          }
          return await native('robot_export', { opts: { name: String(name ?? ''), workflow, parentDir: parent } });
        } catch (err: any) {
          return { ok: false, error: String(err?.message || err) };
        }
      },
      reveal: (target: string) => native('reveal_path', { opts: { target: String(target ?? '') } }).catch(() => false),
    },
  };

  // ---------------- 新能力（rpaNext） ----------------
  const rpaNext: any = {
    app: { info: () => py('app.info', {}), paths: () => native('app_paths') },
    runner: {
      mode: () => getRunnerMode(),
      info: () => getRunnerInfo(),
    },
    uia: {
      pickAtCursor: (delayMs = 3000) => py('uia.pickAtCursor', { delayMs }, { timeoutMs: Math.max(10000, Number(delayMs) + 10000) }),
      tree: (opts: any) => py('uia.tree', opts || {}),
      find: (opts: any) => py('uia.find', opts || {}),
      atPoint: (x: number, y: number) => py('uia.atPoint', { x: Math.round(Number(x) || 0), y: Math.round(Number(y) || 0) }),
      click: (opts: any) => py('uia.click', {
        element: opts?.element,
        x: opts?.x,
        y: opts?.y,
        button: opts?.button || 'left',
        clickCount: Math.max(1, Number(opts?.clickCount) || 1),
        mode: opts?.mode || 'auto',
        activate: opts?.activate !== false,
      }),
      setValue: (opts: any) => py('uia.setValue', {
        element: opts?.element,
        text: opts?.text ?? '',
        mode: opts?.mode || 'auto',
        clear: opts?.clear !== false,
        activate: opts?.activate !== false,
      }),
      getText: (opts: any) => py('uia.getText', { element: opts?.element, mode: opts?.mode || 'auto', maxLength: Number(opts?.maxLength) || 20000 }),
      getAttribute: (opts: any) => py('uia.getAttribute', { element: opts?.element }),
      wait: (opts: any) => py('uia.wait', {
        element: opts?.element,
        timeoutSec: Number(opts?.timeoutSec ?? 5),
        intervalMs: Number(opts?.intervalMs ?? 250),
        state: opts?.state || 'exists',
      }),
      exists: (opts: any) => py('uia.exists', { element: opts?.element, state: opts?.state || 'exists' }),
      pattern: (opts: any) => py('uia.pattern', { element: opts?.element, action: opts?.action || 'invoke', activate: opts?.activate !== false }),
      screenshot: (opts: any) => py('uia.screenshot', { element: opts?.element, hwnd: opts?.hwnd, savePath: opts?.savePath || '' }),
    },
    // agent-desktop：按无障碍 ref 做语义操作（不移动鼠标、不抢焦点）
    ad: {
      status: () => py('ad.status', {}),
      windows: (opts?: any) => py('ad.windows', { app: String(opts?.app ?? '') }),
      snapshot: (opts: any) => py('ad.snapshot', {
        app: String(opts?.app ?? ''),
        window_id: String(opts?.windowId ?? ''),
        surface: String(opts?.surface ?? ''),
        root: String(opts?.root ?? ''),
        compact: opts?.compact !== false,
      }, { timeoutMs: 90000 }),
      find: (opts: any) => py('ad.find', {
        app: String(opts?.app ?? ''),
        role: String(opts?.role ?? ''),
        name: String(opts?.name ?? ''),
        window_id: String(opts?.windowId ?? ''),
        root: String(opts?.root ?? ''),
        surface: String(opts?.surface ?? ''),
        first: opts?.first === true,
      }, { timeoutMs: 90000 }),
      get: (ref: string, prop?: string) => py('ad.get', { ref, prop: String(prop ?? '') }),
      is: (ref: string, prop?: string) => py('ad.is', { ref, prop: String(prop ?? 'enabled') }),
      click: (ref: string) => py('ad.click', { ref }, { timeoutMs: 90000 }),
      setValue: (ref: string, text: string) => py('ad.setValue', { ref, text: String(text ?? '') }, { timeoutMs: 90000 }),
      type: (ref: string, text: string) => py('ad.type', { ref, text: String(text ?? '') }, { timeoutMs: 90000 }),
      select: (ref: string, option: string) => py('ad.select', { ref, option: String(option ?? '') }, { timeoutMs: 90000 }),
      toggle: (ref: string) => py('ad.toggle', { ref }, { timeoutMs: 90000 }),
      press: (app: string, key: string) => py('ad.press', { app, key }, { timeoutMs: 90000 }),
      focus: (ref: string) => py('ad.focus', { ref }, { timeoutMs: 90000 }),
      screenshot: (app: string, path: string, windowId?: string) => py('ad.screenshot', {
        app, path, window_id: String(windowId ?? ''),
      }, { timeoutMs: 90000 }),
    },
    window: {
      list: (opts?: any) => py('window.list', opts || {}),
      find: (opts: any) => py('window.find', opts || {}),
      active: () => py('window.active', {}),
      info: (hwnd: number) => py('window.info', { hwnd }),
      activate: (hwnd: number) => py('window.activate', { hwnd }),
      minimize: (hwnd: number) => py('window.minimize', { hwnd }),
      maximize: (hwnd: number) => py('window.maximize', { hwnd }),
      restore: (hwnd: number) => py('window.restore', { hwnd }),
      close: (hwnd: number, waitMs = 600) => py('window.close', { hwnd, waitMs }),
      moveResize: (opts: any) => py('window.moveResize', {
        hwnd: opts?.hwnd, x: Math.round(Number(opts?.x) || 0), y: Math.round(Number(opts?.y) || 0),
        width: Math.round(Number(opts?.width) || 0), height: Math.round(Number(opts?.height) || 0),
      }),
    },
    recorder: {
      start: (opts?: any) => py('recorder.start', {
        includeMouse: opts?.includeMouse !== false,
        includeKeyboard: opts?.includeKeyboard !== false,
        includeScroll: opts?.includeScroll !== false,
      }),
      stop: () => py('recorder.stop', {}, { timeoutMs: 15000 }),
      status: () => py('recorder.status', {}),
      clear: () => py('recorder.clear', {}),
    },
    ai: {
      getConfig: () => py('ai.getConfig', {}),
      setConfig: (config: Record<string, any>) => py('ai.setConfig', { config: config || {} }),
      listModels: (opts?: any) => py('ai.listModels', {
        baseUrl: String(opts?.baseUrl ?? ''),
        apiKey: String(opts?.apiKey ?? ''),
      }, { timeoutMs: 35000 }),
      chat: (opts: any) => py('ai.chat', {
        prompt: String(opts?.prompt ?? ''),
        system: opts?.system || '',
        history: opts?.history || [],
        temperature: opts?.temperature,
        timeoutSec: opts?.timeoutSec,
        maxTokens: opts?.maxTokens,
      }, { timeoutMs: 180000 }),
      testConnection: () => py('ai.testConnection', {}, { timeoutMs: 60000 }),
      generateWorkflow: (opts: any) => py('ai.generateWorkflow', {
        instruction: String(opts?.instruction ?? ''),
        activities: opts?.activities || [],
        currentWorkflow: opts?.currentWorkflow,
        inspectPage: opts?.inspectPage !== false,
      }, { timeoutMs: 180000 }),
    },
    image: {
      ocr: (opts: any) => py('image.ocr', {
        imageBase64: String(opts?.image ?? ''),
        language: String(opts?.language ?? 'chi_sim+eng'),
      }, { timeoutMs: 120000 }),
    },
  };

  (window as any).electronAPI = electronAPI;
  (window as any).rpaNext = rpaNext;
  console.log('[dictascript] Tauri 兼容层已安装（electronAPI + rpaNext）');
}
