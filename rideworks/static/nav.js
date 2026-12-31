'use strict';

const powerNavigation = document.getElementById('power-nav');
if (powerNavigation) {
  const trigger = powerNavigation.querySelector('summary');
  const menu = powerNavigation.querySelector('.nav-power-menu');
  const sidebar = powerNavigation.closest('.sidebar');
  document.documentElement.classList.add('nav-flyout-enabled');

  const close = restoreFocus => {
    if (!powerNavigation.open) return;
    const focusInMenu = menu.contains(document.activeElement);
    powerNavigation.open = false;
    if (restoreFocus && focusInMenu) trigger.focus();
  };
  const position = () => {
    if (!powerNavigation.open) return;
    const anchor = trigger.getBoundingClientRect();
    const sidebarBounds = sidebar.getBoundingClientRect();
    if (anchor.bottom <= Math.max(0, sidebarBounds.top) || anchor.top >= Math.min(innerHeight, sidebarBounds.bottom)) {
      close(false);
      return;
    }
    const edge = 8, width = menu.offsetWidth, height = menu.offsetHeight;
    const fitsRight = anchor.right + width <= innerWidth - edge;
    const left = fitsRight ? anchor.right : Math.max(edge, Math.min(anchor.left, innerWidth - width - edge));
    let top = fitsRight ? anchor.top : anchor.bottom;
    if (!fitsRight && top + height > innerHeight - edge) top = anchor.top - height;
    top = Math.max(edge, Math.min(top, innerHeight - height - edge));
    menu.style.setProperty('--power-menu-left', `${left}px`);
    menu.style.setProperty('--power-menu-top', `${top}px`);
  };

  powerNavigation.addEventListener('toggle', position);
  trigger.addEventListener('pointerenter', event => {
    if (event.pointerType === 'touch' || powerNavigation.open) return;
    powerNavigation.open = true;
    position();
  });
  powerNavigation.addEventListener('pointerleave', event => {
    if (event.pointerType !== 'touch') close(true);
  });
  menu.addEventListener('click', event => {
    if (event.target.closest('a')) close(true);
  });
  document.addEventListener('pointerdown', event => {
    if (!powerNavigation.contains(event.target)) close(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && powerNavigation.open) {
      close(true);
      event.preventDefault();
    }
  });
  window.addEventListener('resize', position);
  window.addEventListener('scroll', position, true);
}
