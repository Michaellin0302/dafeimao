/* 宿主钩子：把 pywebview 的能力收拢成一个明确的接口。
 *
 * 页面里尽量只用这里暴露的方法，业务数据一律走 /api/*。
 * 没有宿主（例如以后在浏览器里预览）时，每个方法都返回 ok:false + reason，
 * 界面据此把按钮变成明确的说明，而不是「点了没反应」。
 */
(function () {
  const METHODS = ['bridge_state', 'minimize', 'hide', 'show', 'topmost', 'quit', 'pet_toggle', 'pet_recover', 'pet_status'];

  function api() {
    return (window.pywebview && window.pywebview.api) || null;
  }

  function available() {
    const bridge = api();
    if (!bridge) return false;
    return METHODS.some(function (name) {
      return typeof bridge[name] === 'function';
    });
  }

  function call(name) {
    const bridge = api();
    const args = Array.prototype.slice.call(arguments, 1);
    if (!bridge || typeof bridge[name] !== 'function') {
      return Promise.resolve({ ok: false, reason: 'no-host' });
    }
    try {
      const result = bridge[name].apply(bridge, args);
      if (result && typeof result.then === 'function') return result;
      return Promise.resolve(result || { ok: true });
    } catch (error) {
      return Promise.resolve({ ok: false, reason: String(error) });
    }
  }

  window.DaFeiMaoHost = {
    methods: METHODS,
    available: available,
    call: call,
    hide: function () { return call('hide'); },
    show: function () { return call('show'); },
    minimize: function () { return call('minimize'); },
    topmost: function (on) { return call('topmost', on); },
    quit: function () { return call('quit'); },
    petToggle: function () { return call('pet_toggle'); },
  };
})();
