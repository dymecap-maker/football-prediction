let
    Out = #table(type table [#"Excel Refresh (UTC)" = text], {DateTimeZone.ToText(DateTimeZone.UtcNow(), "yyyy-MM-dd HH:mm:ss")})
in
    Out
