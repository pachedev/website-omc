/** @odoo-module **/

/**
 * Odoo's cookies bar dispatches this event as soon as the visitor accepts
 * optional cookies.  The server also guards the initial render; this covers
 * the first page view without making the visitor reload or navigate first.
 */
function loadGoogleTagManager() {
    const containerId = window.__pdevGtmContainerId;
    if (!containerId || document.querySelector('script[src*="googletagmanager.com/gtm.js"]')) {
        return;
    }
    window.dataLayer = window.dataLayer || [];
    window.dataLayer.push({
        'gtm.start': new Date().getTime(),
        event: 'gtm.js',
    });
    const script = document.createElement('script');
    script.async = true;
    script.src = `https://www.googletagmanager.com/gtm.js?id=${encodeURIComponent(containerId)}`;
    script.dataset.pdevGtm = 'true';
    document.head.append(script);
}

document.addEventListener('optionalCookiesAccepted', loadGoogleTagManager);
