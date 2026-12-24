namespace Equinor.Hermes.Configuration.Providers;

public interface IConfigProvider
{
    bool Enabled { get; set; }
    void Apply(ConfigurationProviderContext context);
}

public interface ISectionConfigProvider : IConfigProvider
{
    string? SectionName { get; set; }
}
