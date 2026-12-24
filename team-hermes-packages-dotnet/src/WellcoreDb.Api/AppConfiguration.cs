namespace WellcoreDb.Api;

public sealed class AppConfiguration
{
    public string ApplicationName { get; set; } = string.Empty;
    public string ServiceNowBaseUrl { get; set; } = string.Empty;
    public string ServiceNowToken { get; set; } = string.Empty;
    public int CacheTtlSeconds { get; set; }

    public string AzureSqlConnectionString { get; set; } = string.Empty;

    [ConfigurationKeyName("AZURE_INSTANCE")]
    public string AzureInstance { get; set; } = string.Empty;

    [ConfigurationKeyName("shared-OsduClientSecret")]
    public string OsduClientSecret { get; set; } = string.Empty;

    [ConfigurationKeyName("ssdf-pressuredb-dsqc-client-secret")]
    public string PressureDbClientSecret { get; set; } = string.Empty;
    
}
