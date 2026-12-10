/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { WebsiteBuilderClientAction } from "@website/client_actions/website_preview/website_builder_action";

// In Odoo 20 the main preview can finish loading before `/website/iframefallback`.
// The core resolver then calls `fallback.contentDocument.documentElement`
// unconditionally and crashes the editor. Defer that resolver until the helper
// iframe is ready; the original code subsequently performs all normal setup.
patch(WebsiteBuilderClientAction.prototype, {
    setIframeLoaded() {
        super.setIframeLoaded(...arguments);
        const resolveWhenReady = this.resolveIframeLoaded;
        let waitingForFallback = false;
        this.resolveIframeLoaded = () => {
            const fallback = this.iframefallback();
            if (!fallback?.contentDocument?.documentElement) {
                if (!waitingForFallback && fallback) {
                    waitingForFallback = true;
                    fallback.addEventListener("load", () => resolveWhenReady(), { once: true });
                }
                return;
            }
            resolveWhenReady();
        };
    },
});
