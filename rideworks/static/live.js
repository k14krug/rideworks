'use strict';
// RideWorks Live layout editor: cosmetic client work only. The server
// re-validates every action, so this script never decides saved state.
//
// The module Content-Security-Policy is `script-src 'self'` and `style-src
// 'self'`, so this file must not depend on inline scripts or inline style
// attributes. Dynamic preview styling is applied through the CSS Object Model,
// which the CSP permits.
(() => {
  const panel = document.getElementById('rideworks-live');
  if (!panel) return;

  const strip = panel.querySelector('#live-preview-strip');
  const dataBlock = document.getElementById('live-preview-data');

  const applyPreview = () => {
    if (!strip) return;
    let config;
    try {
      config = JSON.parse(dataBlock ? dataBlock.textContent : '{}');
    } catch (error) {
      return;
    }
    strip.style.setProperty('--live-preview-font', config.font_size + 'px');
    strip.style.setProperty('--live-preview-opacity', String(config.background_opacity));
    strip.style.setProperty('--live-preview-value', config.value_color);
    strip.style.setProperty('--live-preview-label', config.label_color);
    strip.style.setProperty('--live-preview-bg', config.background);
    strip.style.height = config.height + 'px';
  };
  applyPreview();

  const colorMap = {value_color: '--live-preview-value', label_color: '--live-preview-label',
                    background: '--live-preview-bg'};
  for (const input of panel.querySelectorAll('input[type="color"][data-live-color]')) {
    input.addEventListener('input', () => {
      if (!strip) return;
      const variable = colorMap[input.dataset.liveColor];
      if (variable) strip.style.setProperty(variable, input.value);
    });
  }

  // Keep the hidden field order identical to the displayed order before submit.
  const fields = panel.querySelector('#live-fields');
  if (fields) {
    const form = fields.closest('form');
    if (form) {
      form.addEventListener('submit', () => {
        const order = [...fields.querySelectorAll('input[name="fields"]')].map(input => input.value);
        for (const input of fields.querySelectorAll('input[name="fields"]')) input.remove();
        for (const value of order) {
          const hidden = document.createElement('input');
          hidden.type = 'hidden';
          hidden.name = 'fields';
          hidden.value = value;
          fields.append(hidden);
        }
      });
    }
  }

  // Destructive layout actions confirm through a dialog, not an inline handler.
  for (const button of panel.querySelectorAll('[data-live-confirm]')) {
    button.addEventListener('click', event => {
      if (!window.confirm(button.dataset.liveConfirm)) event.preventDefault();
    });
  }

  // Copy an exported file's contents into the paste box for convenience.
  const importText = panel.querySelector('#live-import-text');
  const file = panel.querySelector('#live-import-file');
  if (importText && file) {
    file.addEventListener('change', async () => {
      if (!file.files || !file.files.length) return;
      try {
        importText.value = await file.files[0].text();
      } catch (error) {
        importText.value = '';
      }
    });
  }
})();
