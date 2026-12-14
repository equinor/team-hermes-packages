using Azure.Core;
using Microsoft.Extensions.Configuration;

namespace Equinor.Hermes.Configuration;

public sealed class HermesConfigurationOptions
{
    public string? SectionName { get; set; }
    public bool Required { get; set; } = false;
    public Action<BinderOptions>? ConfigureBinder { get; set; }
    public IList<string> AdditionalJsonFiles { get; } = new List<string>();
    public HermesAzureConfigurationOptions Azure { get; } = new();
}

public sealed class HermesAzureConfigurationOptions
{
    public bool Enabled { get; set; } = true;

    public string AppConfigEndpointsKey { get; set; } = "AzureConfiguration:AppConfigEndpoints";
    public string AppConfigEndpointKey { get; set; } = "AzureConfiguration:AppConfigEndpoint";
    public string KeyVaultUrisKey { get; set; } = "AzureConfiguration:KeyVaultUris";
    public string KeyVaultUriKey { get; set; } = "AzureConfiguration:KeyVaultUri";

    public IList<string> AppConfigurationEndpoints { get; } = new List<string>();
    public IList<string> KeyVaultUris { get; } = new List<string>();

    public TokenCredential? Credential { get; set; }
}