using Azure.Core;
using Azure.Extensions.AspNetCore.Configuration.Secrets;
using Azure.Identity;
using Azure.Security.KeyVault.Secrets;
using Equinor.Hermes.Configuration.Providers;
using Microsoft.Extensions.Configuration;

namespace Equinor.Hermes.Configuration;

public sealed class HermesConfigurationOptions
{
    public bool Required { get; set; } = false;

    // Ordered list; later source can override earlier values.
    public IList<IConfigProvider> Providers { get; } = new List<IConfigProvider>();
}

//public interface IConfigSource
//{
//    bool Enabled { get; set; }
//    void Apply(ConfigurationSourceContext context);
//}

//public interface ISectionConfigSource : IConfigSource
//{
//    string? SectionName { get; set; }
//}

//public sealed class ConfigurationSourceContext
//{
//    public ConfigurationSourceContext(IConfigurationManager configurationManager, IList<string> warnings)
//    {
//        ConfigurationManager = configurationManager ?? throw new ArgumentNullException(nameof(configurationManager));
//        Warnings = warnings ?? throw new ArgumentNullException(nameof(warnings));
//    }

//    public IConfigurationManager ConfigurationManager { get; }
//    public IList<string> Warnings { get; }
//}

//public abstract class JsonFileConfigSourceBase : ISectionConfigSource
//{
//    public bool Enabled { get; set; } = true;
//    public string? SectionName { get; set; }
//    public bool Optional { get; set; } = true;
//    public bool ReloadOnChange { get; set; } = true;

//    protected abstract string? ResolveFilePath();

//    public void Apply(ConfigurationSourceContext context)
//    {
//        if (!Enabled) return;

//        var filePath = ResolveFilePath();
//        if (string.IsNullOrWhiteSpace(filePath))
//        {
//            context.Warnings.Add($"`{GetType().Name}` has empty file path. Source ignored.");
//            return;
//        }

//        context.ConfigurationManager.AddJsonFile(filePath, Optional, ReloadOnChange);
//    }
//}

//public sealed class AppSettingsConfigSource : JsonFileConfigSourceBase
//{
//    public string FileName { get; set; } = "appsettings.json";

//    protected override string? ResolveFilePath() => FileName;
//}

//public sealed class FileConfigSource : JsonFileConfigSourceBase
//{
//    public string Path { get; set; } = string.Empty;

//    protected override string? ResolveFilePath() => Path;
//}

//public sealed class AzureAppConfigSource : ISectionConfigSource
//{
//    public bool Enabled { get; set; } = true;
//    public string? SectionName { get; set; }

//    // Single endpoint per source instance
//    public string? Endpoint { get; set; }

//    // Optional fallback key (if Endpoint is not set directly)
//    public string EndpointConfigKey { get; set; } = "AzureConfiguration:AppConfigEndpoint";

//    public TokenCredential? Credential { get; set; }

//    public void Apply(ConfigurationSourceContext context)
//    {
//        if (!Enabled) return;

//        var endpoint = !string.IsNullOrWhiteSpace(Endpoint)
//            ? Endpoint
//            : ConfigSourceHelpers.ReadSingleValue(context.ConfigurationManager, EndpointConfigKey);

//        if (string.IsNullOrWhiteSpace(endpoint))
//        {
//            context.Warnings.Add($"`{nameof(AzureAppConfigSource)}` endpoint not configured.");
//            return;
//        }

//        var credential = Credential ?? new DefaultAzureCredential();

//        context.ConfigurationManager.AddAzureAppConfiguration(options =>
//            options
//                .Connect(new Uri(endpoint), credential)
//                .ConfigureKeyVault(kv => kv.SetCredential(credential)));
//    }
//}

//public sealed class AzureKeyVaultConfigSource : ISectionConfigSource
//{
//    public bool Enabled { get; set; } = true;
//    public string? SectionName { get; set; }

//    // Single URI per source instance
//    public string? KeyVaultUri { get; set; }

//    // Optional fallback key (if KeyVaultUri is not set directly)
//    public string KeyVaultUriConfigKey { get; set; } = "AzureConfiguration:KeyVaultUri";

//    public TokenCredential? Credential { get; set; }
//    public KeyVaultSecretManager SecretManager { get; set; } = new();

//    public void Apply(ConfigurationSourceContext context)
//    {
//        if (!Enabled) return;

//        var keyVaultUri = !string.IsNullOrWhiteSpace(KeyVaultUri)
//            ? KeyVaultUri
//            : ConfigSourceHelpers.ReadSingleValue(context.ConfigurationManager, KeyVaultUriConfigKey);

//        if (string.IsNullOrWhiteSpace(keyVaultUri))
//        {
//            context.Warnings.Add($"`{nameof(AzureKeyVaultConfigSource)}` key vault uri not configured.");
//            return;
//        }

//        var credential = Credential ?? new DefaultAzureCredential();
//        var client = new SecretClient(new Uri(keyVaultUri), credential);

//        context.ConfigurationManager.AddAzureKeyVault(client, SecretManager);
//    }
//}

internal static class ConfigSourceHelpers
{
    public static string? ReadSingleValue(IConfiguration config, string key)
    {
        var value = config[key];
        return string.IsNullOrWhiteSpace(value) ? null : value.Trim();
    }
}
