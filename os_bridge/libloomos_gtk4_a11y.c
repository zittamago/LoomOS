/*
 * libloomos_gtk4_a11y.c — LoomOS OS-level GTK4 / Libadwaita AT-SPI actionability bridge.
 *
 * Problem on stock Fedora/GNOME GTK4 (4.x) + Libadwaita:
 *   Several interactive GTK4/Libadwaita widget classes expose ZERO AT-SPI actions
 *   (n_actions == 0) despite supporting native activation inside GTK4:
 *     - GtkCheckButton (both checkboxes and radio buttons, e.g. Zenity checklist/radiolist)
 *     - GtkListBoxRow / AdwActionRow / AdwExpanderRow / AdwSwitchRow / AdwComboRow
 *       (Settings sidebar rows, subpage navigation rows, preference rows)
 *     - GtkFlowBoxChild (Settings wallpaper grid, icon/theme pickers)
 *
 * Mechanism (zero GTK4 headers required, zero non-GTK process impact):
 *   1. Interposes gtk_window_present / gtk_widget_set_visible / gtk_init / gtk_init_check
 *      and resolves GTK4/GObject/GIO symbols lazily from RTLD_DEFAULT.
 *      Non-GTK processes never trigger initialization and never load libgtk-4.
 *   2. Registers a single GObject emission hook on GtkWidget::map.
 *   3. On first map of each qualifying interactive widget, attaches a lightweight
 *      GSimpleActionGroup under prefix "loomos" ("loomos.toggle" or "loomos.activate")
 *      via gtk_widget_insert_action_group(). GTK4's own GtkAtSpiAction automatically
 *      exposes these actions over standard org.a11y.atspi.Action.
 *   4. Action handlers check gtk_widget_is_sensitive() and gtk_widget_get_mapped()
 *      before activating, preventing disabled/unmapped controls from firing.
 *
 * Build:
 *   gcc -shared -fPIC -O2 -Wall -Wextra -o libloomos_gtk4_a11y.so libloomos_gtk4_a11y.c -ldl
 *
 * Usage:
 *   LD_PRELOAD=/path/to/libloomos_gtk4_a11y.so <gtk4-app>
 *   Set LOOMOS_GTK4_A11Y=0 to disable at runtime without unsetting LD_PRELOAD.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned long GType;
typedef int gboolean;
typedef unsigned int guint;
typedef unsigned long gulong;
typedef void *gpointer;

typedef gboolean (*GSignalEmissionHook)(
    void *ihint,
    guint n_param_values,
    const void *param_values,
    gpointer data);

/* Lazily resolved GLib / GObject / GIO / GTK4 / Libadwaita function pointers */
static struct {
    int resolved;
    int available;

    /* GObject / GIO */
    GType (*g_type_from_name)(const char *);
    gboolean (*g_type_check_instance_is_a)(void *, GType);
    void *(*g_type_class_ref)(GType);
    guint (*g_signal_lookup)(const char *, GType);
    gulong (*g_signal_add_emission_hook)(guint, uint32_t, GSignalEmissionHook, gpointer, void *);
    void *(*g_value_get_object)(const void *);
    void *(*g_object_get_data)(void *, const char *);
    void (*g_object_set_data)(void *, const char *, void *);
    void (*g_object_unref)(void *);
    gulong (*g_signal_connect_data)(void *, const char *, void *, void *, void *, int);
    void *(*g_simple_action_group_new)(void);
    void *(*g_simple_action_new)(const char *, const void *);
    void (*g_action_map_add_action)(void *, void *);

    /* GTK4 */
    GType (*gtk_widget_get_type)(void);
    gboolean (*gtk_widget_activate)(void *);
    gboolean (*gtk_widget_is_sensitive)(void *);
    gboolean (*gtk_widget_get_mapped)(void *);
    gboolean (*gtk_widget_get_focusable)(void *);
    void *(*gtk_widget_get_parent)(void *);
    void (*gtk_widget_insert_action_group)(void *, const char *, void *);
    gboolean (*gtk_widget_grab_focus)(void *);
    GType (*gtk_check_button_get_type)(void);
    GType (*gtk_list_box_row_get_type)(void);
    gboolean (*gtk_list_box_row_get_activatable)(void *);
    gboolean (*gtk_list_box_row_get_selectable)(void *);
    GType (*gtk_list_box_get_type)(void);
    void (*gtk_list_box_select_row)(void *, void *);
    GType (*gtk_flow_box_child_get_type)(void);
    GType (*gtk_flow_box_get_type)(void);
    void (*gtk_flow_box_select_child)(void *, void *);
    GType (*gtk_popover_get_type)(void);
    void (*gtk_popover_popdown)(void *);
    GType (*gtk_drop_down_get_type)(void);
    void (*gtk_drop_down_set_selected)(void *, guint);
    void *(*gtk_widget_get_ancestor)(void *, GType);
    void *(*gtk_widget_get_first_child)(void *);
    void *(*gtk_widget_get_next_sibling)(void *);
    gboolean (*gtk_widget_activate_action_variant)(void *, const char *, void *);
    void *(*g_variant_new_uint32)(uint32_t);

    /* Libadwaita (optional — NULL in pure GTK4 apps) */
    void (*adw_action_row_activate)(void *);
    void (*adw_combo_row_set_selected)(void *, guint);
} api;

static int g_hook_installed = 0;
static int g_debug = 0;

static void *sym(const char *name) {
    return dlsym(RTLD_DEFAULT, name);
}

static int resolve_api(void) {
    if (api.resolved) {
        return api.available;
    }
    const char *disable = getenv("LOOMOS_GTK4_A11Y");
    if (disable && strcmp(disable, "0") == 0) {
        api.resolved = 1;
        api.available = 0;
        return 0;
    }
    const char *dbg = getenv("LOOMOS_GTK4_A11Y_DEBUG");
    if (dbg && strcmp(dbg, "1") == 0) {
        g_debug = 1;
    }

    /* Check if GTK4 is loaded in this process at all. */
    api.gtk_widget_get_type = sym("gtk_widget_get_type");
    if (!api.gtk_widget_get_type) {
        /* Do NOT permanently mark resolved=1 yet in case libgtk-4 is dlopen'd later (e.g. Python GI). */
        return 0;
    }

    api.g_type_from_name = sym("g_type_from_name");
    api.g_type_check_instance_is_a = sym("g_type_check_instance_is_a");
    api.g_type_class_ref = sym("g_type_class_ref");
    api.g_signal_lookup = sym("g_signal_lookup");
    api.g_signal_add_emission_hook = sym("g_signal_add_emission_hook");
    api.g_value_get_object = sym("g_value_get_object");
    api.g_object_get_data = sym("g_object_get_data");
    api.g_object_set_data = sym("g_object_set_data");
    api.g_object_unref = sym("g_object_unref");
    api.g_signal_connect_data = sym("g_signal_connect_data");
    api.g_simple_action_group_new = sym("g_simple_action_group_new");
    api.g_simple_action_new = sym("g_simple_action_new");
    api.g_action_map_add_action = sym("g_action_map_add_action");

    api.gtk_widget_activate = sym("gtk_widget_activate");
    api.gtk_widget_is_sensitive = sym("gtk_widget_is_sensitive");
    api.gtk_widget_get_mapped = sym("gtk_widget_get_mapped");
    api.gtk_widget_get_focusable = sym("gtk_widget_get_focusable");
    api.gtk_widget_get_parent = sym("gtk_widget_get_parent");
    api.gtk_widget_insert_action_group = sym("gtk_widget_insert_action_group");
    api.gtk_widget_grab_focus = sym("gtk_widget_grab_focus");
    api.gtk_check_button_get_type = sym("gtk_check_button_get_type");
    api.gtk_list_box_row_get_type = sym("gtk_list_box_row_get_type");
    api.gtk_list_box_row_get_activatable = sym("gtk_list_box_row_get_activatable");
    api.gtk_list_box_row_get_selectable = sym("gtk_list_box_row_get_selectable");
    api.gtk_list_box_get_type = sym("gtk_list_box_get_type");
    api.gtk_list_box_select_row = sym("gtk_list_box_select_row");
    api.gtk_flow_box_child_get_type = sym("gtk_flow_box_child_get_type");
    api.gtk_flow_box_get_type = sym("gtk_flow_box_get_type");
    api.gtk_flow_box_select_child = sym("gtk_flow_box_select_child");
    api.gtk_popover_get_type = sym("gtk_popover_get_type");
    api.gtk_popover_popdown = sym("gtk_popover_popdown");
    api.gtk_drop_down_get_type = sym("gtk_drop_down_get_type");
    api.gtk_drop_down_set_selected = sym("gtk_drop_down_set_selected");
    api.gtk_widget_get_ancestor = sym("gtk_widget_get_ancestor");
    api.gtk_widget_get_first_child = sym("gtk_widget_get_first_child");
    api.gtk_widget_get_next_sibling = sym("gtk_widget_get_next_sibling");
    api.gtk_widget_activate_action_variant = sym("gtk_widget_activate_action_variant");
    api.g_variant_new_uint32 = sym("g_variant_new_uint32");

    api.adw_action_row_activate = sym("adw_action_row_activate");
    api.adw_combo_row_set_selected = sym("adw_combo_row_set_selected");

    api.resolved = 1;
    api.available = (api.g_type_from_name &&
                     api.g_type_check_instance_is_a &&
                     api.g_signal_lookup &&
                     api.g_signal_add_emission_hook &&
                     api.g_value_get_object &&
                     api.g_object_get_data &&
                     api.g_object_set_data &&
                     api.g_object_unref &&
                     api.g_signal_connect_data &&
                     api.g_simple_action_group_new &&
                     api.g_simple_action_new &&
                     api.g_action_map_add_action &&
                     api.gtk_widget_activate &&
                     api.gtk_widget_is_sensitive &&
                     api.gtk_widget_get_mapped &&
                     api.gtk_widget_get_parent &&
                     api.gtk_widget_insert_action_group) ? 1 : 0;
    return api.available;
}

static int is_type_name(void *obj, const char *type_name) {
    if (!obj || !api.g_type_from_name || !api.g_type_check_instance_is_a) {
        return 0;
    }
    GType t = api.g_type_from_name(type_name);
    if (!t) {
        return 0;
    }
    return api.g_type_check_instance_is_a(obj, t) ? 1 : 0;
}

static void on_check_toggle(void *action, void *parameter, void *user_data) {
    (void)action;
    (void)parameter;
    void *widget = user_data;
    if (!widget || !api.gtk_widget_get_mapped(widget) || !api.gtk_widget_is_sensitive(widget)) {
        return;
    }
    api.gtk_widget_activate(widget);
}

static void on_listbox_row_activate(void *action, void *parameter, void *user_data) {
    (void)action;
    (void)parameter;
    void *row = user_data;
    if (!row || !api.gtk_widget_get_mapped(row) || !api.gtk_widget_is_sensitive(row)) {
        return;
    }
    /* Select in parent GtkListBox first if selectable (covers sidebar panels driven by row-selected). */
    if (api.gtk_list_box_row_get_selectable && api.gtk_list_box_get_type &&
        api.gtk_list_box_select_row && api.gtk_list_box_row_get_selectable(row)) {
        void *parent = api.gtk_widget_get_parent(row);
        if (parent && api.g_type_check_instance_is_a(parent, api.gtk_list_box_get_type())) {
            api.gtk_list_box_select_row(parent, row);
        }
    }
    /* Activate via AdwActionRow or GtkWidget::activate (covers subpage rows, switches, combos, expanders). */
    if (!api.adw_action_row_activate) {
        api.adw_action_row_activate = sym("adw_action_row_activate");
    }
    if (is_type_name(row, "AdwActionRow") && api.adw_action_row_activate) {
        /* Note: for AdwComboRow/AdwExpanderRow/AdwSwitchRow/AdwActionRow, gtk_widget_activate
         * dispatches through the widget's activate signal (which calls row-activated on GtkListBox
         * and activates AdwActionRow's activatable_widget / opens AdwComboRow popover). */
        if (!api.gtk_widget_activate(row)) {
            api.adw_action_row_activate(row);
        }
        return;
    }
    if (!api.gtk_list_box_row_get_activatable || api.gtk_list_box_row_get_activatable(row)) {
        api.gtk_widget_activate(row);
    }
}

static void on_flowbox_child_activate(void *action, void *parameter, void *user_data) {
    (void)action;
    (void)parameter;
    void *child = user_data;
    if (!child || !api.gtk_widget_get_mapped(child) || !api.gtk_widget_is_sensitive(child)) {
        return;
    }
    if (api.gtk_flow_box_get_type && api.gtk_flow_box_select_child) {
        void *parent = api.gtk_widget_get_parent(child);
        if (parent && api.g_type_check_instance_is_a(parent, api.gtk_flow_box_get_type())) {
            api.gtk_flow_box_select_child(parent, child);
        }
    }
    api.gtk_widget_activate(child);
}

static void on_popover_listitem_activate(void *action, void *parameter, void *user_data) {
    (void)action;
    (void)parameter;
    void *item = user_data;
    if (!item || !api.gtk_widget_get_mapped(item) || !api.gtk_widget_is_sensitive(item)) {
        return;
    }
    void *parent = api.gtk_widget_get_parent(item);
    if (!parent || !api.gtk_widget_get_first_child || !api.gtk_widget_get_next_sibling) {
        return;
    }
    GType item_ty = api.g_type_from_name("GtkListItemWidget");
    guint pos = 0;
    int found = 0;
    for (void *c = api.gtk_widget_get_first_child(parent); c; c = api.gtk_widget_get_next_sibling(c)) {
        if (c == item) {
            found = 1;
            break;
        }
        if (!item_ty || api.g_type_check_instance_is_a(c, item_ty)) {
            pos++;
        }
    }
    if (!found) {
        return;
    }
    void *popover = (api.gtk_widget_get_ancestor && api.gtk_popover_get_type)
                        ? api.gtk_widget_get_ancestor(item, api.gtk_popover_get_type())
                        : NULL;
    /* 1. AdwComboRow popover: set selected index directly and close popover. */
    if (!api.adw_combo_row_set_selected) {
        api.adw_combo_row_set_selected = sym("adw_combo_row_set_selected");
    }
    GType combo_ty = api.g_type_from_name("AdwComboRow");
    if (combo_ty && api.gtk_widget_get_ancestor && api.adw_combo_row_set_selected) {
        void *combo = api.gtk_widget_get_ancestor(item, combo_ty);
        if (combo) {
            api.adw_combo_row_set_selected(combo, pos);
            if (popover && api.gtk_popover_popdown) {
                api.gtk_popover_popdown(popover);
            }
            return;
        }
    }
    /* 2. GtkDropDown popover: set selected index directly and close popover. */
    if (api.gtk_drop_down_get_type && api.gtk_widget_get_ancestor && api.gtk_drop_down_set_selected) {
        void *dd = api.gtk_widget_get_ancestor(item, api.gtk_drop_down_get_type());
        if (dd) {
            api.gtk_drop_down_set_selected(dd, pos);
            if (popover && api.gtk_popover_popdown) {
                api.gtk_popover_popdown(popover);
            }
            return;
        }
    }
    /* 3. Generic GtkListView inside popover: emit list.activate-item(pos). */
    if (api.gtk_widget_activate_action_variant && api.g_variant_new_uint32) {
        api.gtk_widget_activate_action_variant(parent, "list.activate-item", api.g_variant_new_uint32(pos));
    }
}

static void attach_action(void *widget, const char *action_name, void (*callback)(void *, void *, void *)) {
    void *group = api.g_simple_action_group_new();
    if (!group) return;
    void *act = api.g_simple_action_new(action_name, NULL);
    if (!act) {
        api.g_object_unref(group);
        return;
    }
    api.g_signal_connect_data(act, "activate", (void *)callback, widget, NULL, 0);
    api.g_action_map_add_action(group, act);
    api.g_object_unref(act);
    api.gtk_widget_insert_action_group(widget, "loomos", group);
    api.g_object_unref(group);
}

static gboolean on_widget_map(
    void *ihint,
    guint n_param_values,
    const void *param_values,
    gpointer data) {
    (void)ihint;
    (void)data;
    if (n_param_values < 1 || !param_values) {
        return 1;
    }
    void *widget = api.g_value_get_object(param_values);
    if (!widget) {
        return 1;
    }
    if (api.g_object_get_data(widget, "loomos-a11y-wired")) {
        return 1;
    }
    api.g_object_set_data(widget, "loomos-a11y-wired", (void *)1);

    /* 1. GtkCheckButton (checkboxes + radio buttons) */
    if (api.gtk_check_button_get_type &&
        api.g_type_check_instance_is_a(widget, api.gtk_check_button_get_type())) {
        attach_action(widget, "toggle", on_check_toggle);
        if (g_debug) fprintf(stderr, "[loomos-gtk4] wired GtkCheckButton %p\n", widget);
        return 1;
    }

    /* 2. GtkListBoxRow (Settings sidebar, AdwActionRow, AdwComboRow, AdwExpanderRow, AdwSwitchRow) */
    if (api.gtk_list_box_row_get_type &&
        api.g_type_check_instance_is_a(widget, api.gtk_list_box_row_get_type())) {
        /* AdwEntryRow (incl. AdwPasswordEntryRow) and AdwSpinRow expose their own
         * text/spin controls directly; do not expose the outer row as a duplicate button. */
        if (is_type_name(widget, "AdwEntryRow") ||
            is_type_name(widget, "AdwSpinRow")) {
            return 1;
        }
        int is_adw = is_type_name(widget, "AdwActionRow") ||
                     is_type_name(widget, "AdwExpanderRow") ||
                     is_type_name(widget, "AdwSwitchRow") ||
                     is_type_name(widget, "AdwComboRow");
        int activatable = api.gtk_list_box_row_get_activatable
                              ? api.gtk_list_box_row_get_activatable(widget)
                              : 0;
        int selectable = api.gtk_list_box_row_get_selectable
                             ? api.gtk_list_box_row_get_selectable(widget)
                             : 0;
        int focusable = api.gtk_widget_get_focusable
                            ? api.gtk_widget_get_focusable(widget)
                            : 0;
        /* Skip static/non-interactive container rows (e.g. disabled status placeholder row). */
        if (is_adw || activatable || (selectable && focusable)) {
            const char *aname = is_type_name(widget, "AdwSwitchRow") ? "toggle" : "activate";
            attach_action(widget, aname, on_listbox_row_activate);
            if (g_debug) fprintf(stderr, "[loomos-gtk4] wired GtkListBoxRow %p (%s)\n", widget, aname);
        }
        return 1;
    }

    /* 3. GtkFlowBoxChild (Background wallpaper grid, icon/theme pickers) */
    if (api.gtk_flow_box_child_get_type &&
        api.g_type_check_instance_is_a(widget, api.gtk_flow_box_child_get_type())) {
        attach_action(widget, "activate", on_flowbox_child_activate);
        if (g_debug) fprintf(stderr, "[loomos-gtk4] wired GtkFlowBoxChild %p\n", widget);
        return 1;
    }

    /* 4. GtkListItemWidget inside a GtkPopover (AdwComboRow / GtkDropDown dropdown options) */
    if (is_type_name(widget, "GtkListItemWidget") &&
        api.gtk_widget_get_ancestor && api.gtk_popover_get_type &&
        api.gtk_widget_get_ancestor(widget, api.gtk_popover_get_type())) {
        attach_action(widget, "activate", on_popover_listitem_activate);
        if (g_debug) fprintf(stderr, "[loomos-gtk4] wired popover GtkListItemWidget %p\n", widget);
        return 1;
    }

    return 1;
}

static void maybe_install_hooks(int allow_class_ref) {
    if (g_hook_installed) {
        return;
    }
    if (!resolve_api()) {
        return;
    }
    GType wtype = api.gtk_widget_get_type();
    if (!wtype) {
        return;
    }
    guint map_sig = api.g_signal_lookup("map", wtype);
    if (!map_sig && allow_class_ref && api.g_type_class_ref) {
        void *cls = api.g_type_class_ref(wtype);
        (void)cls;
        map_sig = api.g_signal_lookup("map", wtype);
    }
    if (!map_sig) {
        return;
    }
    api.g_signal_add_emission_hook(map_sig, 0, on_widget_map, NULL, NULL);
    g_hook_installed = 1;
    if (g_debug) {
        fprintf(stderr, "[loomos-gtk4] installed GtkWidget::map hook (sig=%u)\n", map_sig);
    }
}

/* Interpose GTK4 entrypoints — only invoked in GTK4 processes. */

void gtk_init(void) {
    static void (*real_fn)(void) = NULL;
    if (!real_fn) real_fn = dlsym(RTLD_NEXT, "gtk_init");
    if (real_fn) real_fn();
    maybe_install_hooks(1);
}

gboolean gtk_init_check(void) {
    static gboolean (*real_fn)(void) = NULL;
    if (!real_fn) real_fn = dlsym(RTLD_NEXT, "gtk_init_check");
    gboolean ok = real_fn ? real_fn() : 0;
    if (ok) maybe_install_hooks(1);
    return ok;
}

void gtk_window_present(void *window) {
    static void (*real_fn)(void *) = NULL;
    if (!real_fn) real_fn = dlsym(RTLD_NEXT, "gtk_window_present");
    maybe_install_hooks(1);
    if (real_fn) real_fn(window);
}

void gtk_widget_set_visible(void *widget, gboolean visible) {
    static void (*real_fn)(void *, gboolean) = NULL;
    if (!real_fn) real_fn = dlsym(RTLD_NEXT, "gtk_widget_set_visible");
    if (visible && !g_hook_installed) {
        maybe_install_hooks(0);
    }
    if (real_fn) real_fn(widget, visible);
}

int g_application_run(void *application, int argc, char **argv) {
    static int (*real_fn)(void *, int, char **) = NULL;
    if (!real_fn) real_fn = dlsym(RTLD_NEXT, "g_application_run");
    maybe_install_hooks(0);
    return real_fn ? real_fn(application, argc, argv) : 1;
}
