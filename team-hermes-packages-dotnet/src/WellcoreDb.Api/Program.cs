using Equinor.Hermes.Configuration;
using Equinor.Hermes.Configuration.Providers;
using Equinor.Hermes.Core;
using Equinor.Hermes.Integration.ServiceNow;
using Equinor.Hermes.Logging;

namespace WellcoreDb.Api;

public class Program
{
    public static void Main(string[] args)
    {
        var builder = WebApplication.CreateBuilder(args);

        builder.Services.AddAuthorization();
        builder.Services.AddOpenApi();

        builder.Services
            .AddHermes(builder.Configuration, builder.Environment)
            .WithConfiguration<AppConfiguration>(o =>
            {
                o.Providers.Add(new AppSettingsConfigProvider
                {
                    FileName = "appsettings.json",
                    SectionName = "MyAppConfiguration"
                });

                o.Providers.Add(new AzureAppConfigProvider
                {
                    SectionName = "wellcoredb",
                });

                o.Providers.Add(new AzureKeyVaultConfigProvider
                {
                    SectionName = "shared"
                });
            })
            .WithLogging()
            .WithServiceNowIntegration("ServiceNow")
            .Build();

        var app = builder.Build();

        if (app.Environment.IsDevelopment())
        {
            app.MapOpenApi();
        }

        AppConfiguration appConfig = app.Services.GetRequiredService<AppConfiguration>();

        app.UseAuthorization();
        app.Run();
    }
}
