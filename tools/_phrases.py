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
	"select the address bar": "address bar", "focus the address bar": "address bar", "find on this page": "find on page", "actual size": "reset zoom",
	"copy the selection": "copy selection", "copy selected text": "copy selection", "bold selected text": "bold the selection",
	"italicize selected text": "italicize the selection", "underline selected text": "underline the selection",
	"switch to next tab": "next tab", "switch to previous tab": "previous tab", "go to next tab": "next tab", "go to previous tab": "previous tab",
	"double-click": "double click", "copy a screenshot": "copy screenshot", "open web browser": "open browser", "open finder": "open file explorer",
	"open safari": "open browser", "open system preferences": "open settings", "open photo booth": "open camera",
	"seleccionar todo": "select all", "guardar": "save", "tout sélectionner": "select all", "enregistrer": "save", "alles auswählen": "select all", "speichern": "save",
	"全选": "select all", "全選": "select all", "保存": "save", "儲存": "save", "تحديد الكل": "select all", "حفظ": "save", "chagua zote": "select all", "hifadhi": "save",
	"显示编号": "show numbers", "顯示編號": "show numbers", "隐藏编号": "hide numbers", "隱藏編號": "hide numbers",
	"再滚动一点": "a little more", "再滾動一點": "a little more", "再捲動一點": "a little more",
	"向下滾動": "scroll down", "向上滾動": "scroll up", "向下捲動": "scroll down", "向上捲動": "scroll up",
	"open files": "open file explorer", "open file manager": "open file explorer", "open default browser": "open browser",
	"open vs code": "open visual studio code", "open the browser": "open browser",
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
	key: str = command.rstrip(".!?。！？").casefold()
	if key.startswith(("按", "点", "點", "指出")):
		arrow: re.Match | None = re.fullmatch(r"按下?向?([左右上下])[键鍵]", key)
		if arrow:
			return "press " + {"左": "left", "右": "right", "上": "up", "下": "down"}[arrow[1]]
		badge: re.Match | None = re.fullmatch(r"[点點][击擊][编編][号號]\s*([0-9]{1,2}|[一二三四五六七八九十]{1,3})", key)
		if badge:
			digits: str = "零一二三四五六七八九"
			if badge[1].isascii():
				return "click number " + badge[1]
			for value in range(1, 49):
				tens, units = divmod(value, 10)
				word: str = ""
				if tens:
					word = "十" if tens == 1 else digits[tens] + "十"
				if units:
					word = word + digits[units]
				if badge[1] == word:
					return "click number " + str(value)
			raise ValueError("Choose a number from 1 to 48.")
		if key.startswith("指出"):
			return "point to " + command[2:].rstrip(".!?。").removesuffix("按钮").removesuffix("按鈕").strip()
	if key in ALIASES:
		return ALIASES[key]
	for prefix, action in PREFIXES.items():
		if key.startswith(prefix):
			return action + command[len(prefix):]
	return command
