let
    Src     = Excel.CurrentWorkbook(){[Name = "tblManualInput"]}[Content],
    ClientId = Excel.CurrentWorkbook(){[Name = "ClientId"]}[Content]{0}[Column1],
    fnTxt   = (v) => if v = null or v = "" then null
                     else if Value.Is(v, type time) then Time.ToText(v, "HH:mm")
                     else if Value.Is(v, type datetime) then (if DateTime.Time(v) = #time(0,0,0) then DateTime.ToText(v, "yyyy-MM-dd") else DateTime.ToText(v, "HH:mm"))
                     else if Value.Is(v, type date) then Date.ToText(v, "yyyy-MM-dd")
                     else Text.From(v),
    Live    = Table.SelectRows(Src, each [Home Team] <> null or [Away Team] <> null or [Competition] <> null or [Match Date] <> null),
    Recs    = List.Transform(Table.ToRecords(Live), each [row = _[#"#"], match_date = fnTxt(_[Match Date]), competition = fnTxt(_[Competition]),
                     home = fnTxt(_[Home Team]), away = fnTxt(_[Away Team]), kickoff = fnTxt(_[#"Kickoff (HH:MM)"]), fixture_id = fnTxt(_[#"Fixture ID (optional)"])]),
    Body    = Json.FromValue([client_id = ClientId, rows = Recs]),
    Resp    = Json.Document(Web.Contents(pBaseUrl, [RelativePath = "fixtures/manual/sync", Headers = [#"Content-Type" = "application/json"], Content = Body]))[results],
    T       = if List.Count(Resp) = 0 then #table({"row","submission","processing","home_resolved","away_resolved","message","fixture_id"}, {}) else Table.FromRecords(Resp),
    Sel     = Table.SelectColumns(T, {"row","submission","processing","home_resolved","away_resolved","message","fixture_id"}, MissingField.UseNull),
    Out     = Table.RenameColumns(Sel, {"row","#"},{"submission","Submission Status"},{"processing","Processing Status"},{"home_resolved","Home Identified As"},
                                        {"away_resolved","Away Identified As"},{"message","Message"},{"fixture_id","Fixture ID"})
in
    Out
