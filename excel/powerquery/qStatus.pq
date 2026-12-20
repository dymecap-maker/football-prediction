let
    Raw = Json.Document(Web.Contents(pBaseUrl, [RelativePath = "status", Headers = [Accept = "application/json"]])),
    T   = Record.ToTable(Raw),
    Out = Table.TransformColumns(Table.RenameColumns(T, {"Name", "Key"}), {"Value", each Text.From(_), type text})
in
    Out
