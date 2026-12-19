"""JS/TS 抽取用的關鍵字表：哪些識別字不是呼叫、不是引用、是類別成員修飾字。"""

NOT_CALLABLE = {"if", "for", "while", "switch", "catch", "function", "return", "typeof", "super", "import", "require",
                "with", "await", "yield", "delete", "void", "in", "of", "instanceof", "do", "else", "case", "as",
                "satisfies", "keyof", "new", "this", "async", "constructor", "throw"}
KEYWORDS = NOT_CALLABLE | {
    "const", "let", "var", "class", "interface", "type", "enum", "export", "default", "from",
    "true", "false", "null", "undefined", "try", "finally", "break", "continue", "extends",
    "implements", "public", "private", "protected", "readonly", "static", "declare", "abstract",
    "override", "get", "set", "string", "number", "boolean", "any", "unknown", "never", "object",
}
MEMBER_MODIFIERS = {"public", "private", "protected", "static", "readonly", "async", "override", "abstract", "get", "set", "declare"}
# class 欄位初始值換行時，前一行以這些運算子結尾代表運算式還沒完（`?` 另外判斷）
CONTINUING_OPERATORS = {"=", "=>", "+", "-", "*", "/", "%", "**", "&&", "||", "??", ",", ".", "?.", "(", "[", ":",
                        "|", "&", "<", "==", "===", "!=", "!==", "<=", ">=", "+=", "-=", "??=", "||=", "&&=",
                        "~", "^", "<<", "*=", "/=", "%=", "**=", "^=", "|=", "&=", "<<=", ">>=", ">>>="}
ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "all", "head", "options"}
DECLARATION_STARTS = ("const", "let", "var", "function", "class", "export", "import", "type", "interface", "declare", "enum")
