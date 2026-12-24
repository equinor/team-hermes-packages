namespace Equinor.Hermes.Configuration.Providers;

public class AppSettingsConfigProvider : JsonFileConfigProviderBase
{
    public string FileName { get; set; } = "appsettings.json";

    protected override string? ResolveFilePath() => FileName;
}

