(path as text, keys as list, labels as list) as table =>
let
    Raw  = Json.Document(Web.Contents(pBaseUrl, [RelativePath = path, Headers = [Accept = "application/json"]])),
    Rows = if Value.Is(Raw, type list) then Raw else {},
    T    = if List.Count(Rows) = 0 then #table(keys, {}) else Table.FromRecords(Rows),
    Sel  = Table.SelectColumns(T, keys, MissingField.UseNull),
    Ren  = Table.RenameColumns(Sel, List.Zip({keys, labels}))
in
    Ren
