"""Consistent, explicit check marks for every ttk checkbox."""
import tkinter as tk


def install_checkmarks(root, style):
    name = 'ClearCheck.indicator'
    if name in style.element_names():
        return
    size = max(16, round(18 * float(root.tk.call('tk', 'scaling')) / (4 / 3)))

    def icon(selected=False, disabled=False, mixed=False, active=False):
        image = tk.PhotoImage(master=root, width=size, height=size)
        border = '#9ca3af' if disabled else '#2563eb' if active or selected else '#64748b'
        fill = '#e5e7eb' if disabled else '#2563eb' if selected else '#ffffff'
        image.put(border, to=(1, 1, size-1, size-1))
        image.put(fill, to=(2, 2, size-2, size-2))
        ink = '#6b7280' if disabled else '#ffffff' if selected else '#2563eb'
        if selected or mixed:
            points = [(4, 9), (7, 12), (14, 5)] if selected else [(5, 9), (13, 9)]
            points = [(round(x*size/18), round(y*size/18)) for x, y in points]
            radius = max(1, round(size/18))
            for (x0, y0), (x1, y1) in zip(points, points[1:]):
                steps = max(abs(x1-x0), abs(y1-y0))
                for i in range(steps+1):
                    x = round(x0+(x1-x0)*i/max(1, steps))
                    y = round(y0+(y1-y0)*i/max(1, steps))
                    image.put(ink, to=(max(2, x-radius), max(2, y-radius),
                                       min(size-2, x+radius+1), min(size-2, y+radius+1)))
        return image

    normal = icon()
    checked = icon(selected=True)
    disabled = icon(disabled=True)
    disabled_checked = icon(selected=True, disabled=True)
    mixed = icon(mixed=True)
    disabled_mixed = icon(mixed=True, disabled=True)
    active = icon(active=True)
    # Keep Tcl images alive for the lifetime of this window.
    root._root()._checkbox_images = [normal, checked, disabled, disabled_checked, mixed, disabled_mixed, active]
    style.element_create(name, 'image', normal,
                         ('disabled', 'selected', disabled_checked),
                         ('disabled', 'alternate', disabled_mixed),
                         ('disabled', disabled), ('selected', checked),
                         ('alternate', mixed), ('active', active), sticky='w', padding=(0, 0, 5, 0))

    def replace_indicator(layout):
        result = []
        for element, options in layout:
            options = dict(options)
            if 'children' in options:
                options['children'] = replace_indicator(options['children'])
            result.append((name if element.endswith('.indicator') else element, options))
        return result

    style.layout('TCheckbutton', replace_indicator(style.layout('TCheckbutton')))
