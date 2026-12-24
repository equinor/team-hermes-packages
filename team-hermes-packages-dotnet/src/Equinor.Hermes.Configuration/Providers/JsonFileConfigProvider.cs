using Microsoft.Extensions.Configuration;

namespace Equinor.Hermes.Configuration.Providers;

public abstract class JsonFileConfigProviderBase : ISectionConfigProvider
{
    public bool Enabled { get; set; } = true;
    public string? SectionName { get; set; }
    public bool Optional { get; set; } = true;
    public bool ReloadOnChange { get; set; } = true;

    protected abstract string? ResolveFilePath();

    public void Apply(ConfigurationProviderContext context)
    {
        if (!Enabled) return;

        var filePath = ResolveFilePath();
        if (string.IsNullOrWhiteSpace(filePath))
        {
            context.Warnings.Add($"`{GetType().Name}` has empty file path. Source ignored.");
            return;
        }

        context.ConfigurationManager.AddJsonFile(filePath, Optional, ReloadOnChange);
    }
}

