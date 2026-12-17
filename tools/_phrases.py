"""Translate only recognized command phrases, leaving dictated text and search terms intact."""
import re

FOLDERS: dict[str, str] = {"downloads": "DOWNLOAD", "documents": "DOCUMENTS", "desktop": "DESKTOP", "pictures": "PICTURES", "music": "MUSIC", "videos": "VIDEOS"}

KEYS: dict[str, str] = {
	"press tab": "Tab", "press escape": "Esc", "press backspace": "Backspace", "press space": "Space",
	"press delete": "Delete", "press shift tab": "Shift+Tab", "redo": "Ctrl+Y", "cut": "Ctrl+X",
	"next tab": "Ctrl+Tab", "previous tab": "Ctrl+Shift+Tab", "reopen closed tab": "Ctrl+Shift+T",
	"zoom in": "Ctrl++", "zoom out": "Ctrl+-", "reset zoom": "Ctrl+0", "find on page": "Ctrl+F",
	"bold the selection": "Ctrl+B", "italicize the selection": "Ctrl+I", "underline the selection": "Ctrl+U",
	"page up": "PageUp", "page down": "PageDown", "go to the top": "Ctrl+Home", "go to the bottom": "Ctrl+End",
	"save as": "Ctrl+Shift+S", "focus address bar": "Ctrl+L", "new window": "Ctrl+N",
}
ALIASES: dict[str, str] = {
	"a bit more": "a little more",
	"go to the next tab": "next tab", "go to the previous tab": "previous tab", "switch to the next tab": "next tab",
	"switch to the previous tab": "previous tab", "open a tab": "new tab", "close this tab": "close tab",
	"reload the page": "refresh", "refresh the page": "refresh", "hit enter": "press enter", "press return": "press enter",
	"select everything": "select all", "copy that": "copy", "paste that": "paste", "undo that": "undo",
	"scroll a little down": "scroll down a bit", "scroll a little up": "scroll up a bit",
	"scroll to the top": "go to the top", "scroll to the bottom": "go to the bottom",
	"make it bigger": "zoom in", "make it smaller": "zoom out",
	"επανάλαβε": "again", "λίγο ακόμα": "a little more", "κύλιση κάτω": "scroll down", "κύλιση πάνω": "scroll up",
	"αντιγραφή": "copy", "επικόλληση": "paste", "αναίρεση": "undo", "αποθήκευση": "save", "επιλογή όλων": "select all",
	"επόμενη καρτέλα": "next tab", "νέα καρτέλα": "new tab", "κλείσε την καρτέλα": "close tab", "πίσω": "go back",
	"ανανέωση": "refresh", "μεγέθυνση": "zoom in", "σμίκρυνση": "zoom out", "παύση": "pause", "σίγαση": "mute",
	"desplázate hacia abajo": "scroll down", "desplázate hacia arriba": "scroll up", "copiar": "copy", "pegar": "paste",
	"nueva pestaña": "new tab", "siguiente pestaña": "next tab", "volver atrás": "go back", "deshacer": "undo",
	"faire défiler vers le bas": "scroll down", "faire défiler vers le haut": "scroll up", "copier": "copy", "coller": "paste",
	"nouvel onglet": "new tab", "onglet suivant": "next tab", "annuler": "undo",
	"nach unten scrollen": "scroll down", "nach oben scrollen": "scroll up", "kopieren": "copy", "einfügen": "paste",
	"neuer tab": "new tab", "nächster tab": "next tab", "rückgängig": "undo",
	"向下滚动": "scroll down", "向上滚动": "scroll up", "复制": "copy", "粘贴": "paste",
	"مرر للأسفل": "scroll down", "مرر للأعلى": "scroll up", "sogeza chini": "scroll down", "sogeza juu": "scroll up",
}
PREFIXES: dict[str, str] = {
	"click on ": "click ", "double-click ": "double click ",
	"άνοιξε ": "open ", "γράψε ": "type ", "πάτησε ": "click ", "αναζήτησε ": "search for ",
	"abre ": "open ", "escribe ": "type ", "haz clic en ": "click ", "ouvre ": "open ", "écris ": "type ",
	"öffne ": "open ", "schreibe ": "type ",
}
FOLLOW: tuple[str, ...] = ("again", "do that again", "a little more", "a little further", "click that")
POLITE: re.Pattern = re.compile(r"^(?:hey daedalus[, ]+|daedalus[, ]+)?(?:(?:could|can|would) you )?(?:please )?", re.I)

def normalize(text: str) -> str:
	command: str = POLITE.sub("", text.strip(), count=1)
	key: str = command.rstrip(".!?").casefold()
	if key in ALIASES:
		return ALIASES[key]
	for prefix, action in PREFIXES.items():
		if key.startswith(prefix):
			return action + command[len(prefix):]
	return command
