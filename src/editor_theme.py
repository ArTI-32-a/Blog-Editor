"""Shared neutral palette for the native Tk and ttk editor surfaces."""

BG = '#000000'
PANEL = '#121212'
CONTROL = '#1a1a1a'
BORDER = '#343434'
HOVER = '#292929'
SELECTED = '#444444'
TEXT = '#e8e8e8'
MUTED = '#adadad'
FOCUS = '#919191'
DISABLED = '#888888'


def apply_theme(root, style):
    root.configure(background=BG)
    for option, color in {
        'Background': BG, 'Foreground': TEXT, 'insertBackground': TEXT,
        'selectBackground': SELECTED, 'inactiveSelectBackground': BORDER,
        'selectForeground': '#ffffff', 'activeBackground': HOVER,
        'activeForeground': '#ffffff', 'disabledForeground': DISABLED,
        'highlightBackground': BORDER, 'highlightColor': FOCUS,
        'Listbox.background': PANEL, 'Listbox.foreground': TEXT,
    }.items():
        root.option_add('*' + option, color)

    # Clam maps active, readonly and focused controls to its own light palette.
    style.configure('.', font='TkDefaultFont', background=BG, foreground=TEXT,
                    fieldbackground=BG, bordercolor=BORDER, lightcolor=BG, darkcolor=BG,
                    selectbackground=SELECTED, selectforeground='#ffffff',
                    troughcolor=BG, arrowcolor=TEXT, insertcolor=TEXT, focuscolor=FOCUS)
    style.map('.', background=[('disabled', BG), ('active', CONTROL)],
              foreground=[('disabled', DISABLED)],
              selectbackground=[('!focus', BORDER)], selectforeground=[('!focus', '#ffffff')])
    states = [('disabled', PANEL), ('pressed', SELECTED), ('active', HOVER)]
    style.configure('TButton', background=CONTROL, lightcolor=CONTROL, darkcolor=CONTROL, padding=6)
    style.map('TButton', background=states, lightcolor=states, darkcolor=states,
              bordercolor=[('pressed', FOCUS), ('active', '#555555')],
              foreground=[('disabled', DISABLED), ('pressed', '#ffffff')])
    style.configure('Format.TButton', background=BG, lightcolor=BG, darkcolor=BG, bordercolor=BG)
    style.map('Format.TButton', bordercolor=states)
    style.map('TCheckbutton', background=[('disabled', BG), ('active', CONTROL)])

    for name in ('TEntry', 'TCombobox'):
        style.configure(name, background=CONTROL, fieldbackground=PANEL,
                        darkcolor=PANEL, lightcolor=PANEL)
        style.map(name, background=states, fieldbackground=[('disabled', BG), ('readonly', PANEL)],
                  foreground=[('disabled', DISABLED), ('readonly', TEXT)],
                  bordercolor=[('focus', FOCUS)], lightcolor=[('focus', PANEL)])
    style.configure('Treeview', background=BG, fieldbackground=BG, foreground=TEXT)
    style.map('Treeview', background=[('selected', SELECTED)], foreground=[('selected', '#ffffff')],
              bordercolor=[('focus', '#555555')])
    for direction in ('Horizontal', 'Vertical'):
        name = direction + '.TScrollbar'
        style.configure(name, background='#484848', troughcolor=BG, arrowcolor=TEXT,
                        bordercolor=PANEL, lightcolor='#484848', darkcolor='#484848')
        style.map(name, background=[('pressed', '#858585'), ('active', '#666666')])
