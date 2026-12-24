using Azure.Core;
using Azure.Extensions.AspNetCore.Configuration.Secrets;
using Azure.Identity;
using Azure.Security.KeyVault.Secrets;
using Microsoft.Extensions.Configuration;

namespace Equinor.Hermes.Configuration.Providers;

public class AzureKeyVaultConfigProvider : ISectionConfigProvider
{
    public bool Enabled { get; set; } = true;
    public string? SectionName { get; set; }

    // Single URI per source instance
    public string? KeyVaultUri { get; set; }

    // Optional fallback key (if KeyVaultUri is not set directly)
    public string KeyVaultUriConfigKey { get; set; } = "AzureConfiguration:KeyVaultUri";

    public TokenCredential? Credential { get; set; }
    public KeyVaultSecretManager SecretManager { get; set; } = new();

    public void Apply(ConfigurationProviderContext context)
    {
        if (!Enabled) return;

        var keyVaultUri = !string.IsNullOrWhiteSpace(KeyVaultUri)
            ? KeyVaultUri
            : ConfigSourceHelpers.ReadSingleValue(context.ConfigurationManager, KeyVaultUriConfigKey);

        if (string.IsNullOrWhiteSpace(keyVaultUri))
        {
            context.Warnings.Add($"`{nameof(AzureKeyVaultConfigProvider)}` key vault uri not configured.");
            return;
        }

        var credential = Credential ?? new DefaultAzureCredential();
        var client = new SecretClient(new Uri(keyVaultUri), credential);

        context.ConfigurationManager.AddAzureKeyVault(client, SecretManager);
    }
}

