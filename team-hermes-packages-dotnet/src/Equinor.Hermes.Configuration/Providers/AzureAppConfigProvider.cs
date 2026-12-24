using Azure.Core;
using Azure.Identity;
using Microsoft.Extensions.Configuration;

namespace Equinor.Hermes.Configuration.Providers;

public class AzureAppConfigProvider : ISectionConfigProvider
{
    public bool Enabled { get; set; } = true;
    public string? SectionName { get; set; }

    // Single endpoint per source instance
    public string? Endpoint { get; set; }

    // Optional fallback key (if Endpoint is not set directly)
    public string EndpointConfigKey { get; set; } = "AzureConfiguration:AppConfigEndpoint";

    public TokenCredential? Credential { get; set; }

    public void Apply(ConfigurationProviderContext context)
    {
        if (!Enabled) return;

        var endpoint = !string.IsNullOrWhiteSpace(Endpoint)
            ? Endpoint
            : ConfigSourceHelpers.ReadSingleValue(context.ConfigurationManager, EndpointConfigKey);

        if (string.IsNullOrWhiteSpace(endpoint))
        {
            context.Warnings.Add($"`{nameof(AzureAppConfigProvider)}` endpoint not configured.");
            return;
        }

        var credential = Credential ?? new DefaultAzureCredential();

        context.ConfigurationManager.AddAzureAppConfiguration(options =>
            options
                .Connect(new Uri(endpoint), credential)
                .ConfigureKeyVault(kv => kv.SetCredential(credential)));
    }
}

