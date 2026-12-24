namespace Equinor.Hermes.Configuration.Providers;

public class FileConfigProvider : JsonFileConfigProviderBase
{
    public string Path { get; set; } = string.Empty;

    protected override string? ResolveFilePath() => Path;
}

