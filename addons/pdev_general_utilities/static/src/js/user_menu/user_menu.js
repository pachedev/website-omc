import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { UserMenu } from "@web/webclient/user_menu/user_menu";

// "Ayuda" y la cuenta o suscripción de Odoo no aplican a los usuarios de nuestros sistemas.
const HIDDEN_ITEMS = ["support", "account", "mysubscription_user_menu"];

patch(UserMenu.prototype, {
    getElements() {
        return super.getElements().filter(
            (item) =>
                !HIDDEN_ITEMS.includes(item.id) &&
                (item.id !== "install_pwa" || session.pdev_show_install_app)
        );
    },
});
