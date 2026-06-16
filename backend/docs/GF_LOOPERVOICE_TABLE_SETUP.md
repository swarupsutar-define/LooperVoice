# GF_LooperVOiceIntegration — Table Setup Guide

This document covers how the `GF_LooperVOiceIntegration` table was added to the Golfler SQL Server database and how to keep the codebase in sync.

---

## 1. Create the Table in SSMS

Run this script on the target SQL Server database:

```sql
CREATE TABLE GF_LooperVOiceIntegration (
    Id                   BIGINT IDENTITY(1,1) PRIMARY KEY,
    ClubId               BIGINT NOT NULL,
    PhoneNumber          NVARCHAR(20) NOT NULL,
    FriendlyNumber       NVARCHAR(20) NULL,
    TwilioSid            NVARCHAR(50) NULL,
    StripeSubscriptionId NVARCHAR(100) NULL,
    WebhookUrl           NVARCHAR(500) NULL,
    Status               NVARCHAR(20) NOT NULL DEFAULT 'active',
    ActivatedAt          DATETIME NULL,
    ReleasedAt           DATETIME NULL,
    CreatedAt            DATETIME NOT NULL DEFAULT GETUTCDATE(),
    UpdatedAt            DATETIME NOT NULL DEFAULT GETUTCDATE(),
    IsDeleted            BIT NOT NULL DEFAULT 0
);
```

---

## 2. Sync the GolflerDB Project via Schema Compare ✅ DONE

This step keeps the Visual Studio database project (`GolflerDB`) in sync with the actual SQL Server database so future deployments include the new table.

1. Open Visual Studio → Solution Explorer
2. Right-click the **GolflerDB** project
3. Click **Schema Compare**
4. Set **Source** = `GolflerDB` (the project)
5. Set **Target** = `GolflerF` (your local DB connection)
6. Click **Compare** button (far left of the Schema Compare toolbar)
7. Review the list of differences — missing columns, tables, indexes
8. Click **Update** to apply all changes to the DB

---

## 3. Update the EDMX Entity Framework Model ⬜ PENDING

After the table exists in SQL Server, update the EF model so PosAPI can use LINQ queries against the new table instead of raw ADO.NET.

1. Open Visual Studio → Solution Explorer → **PosApi** project
2. Navigate to the `.edmx` file (usually `Models/GolflerDataModel.edmx`)
3. Double-click to open the EF Designer
4. Right-click on the designer canvas → **Update Model from Database**
5. In the wizard, go to the **Add** tab
6. Expand **Tables** and check `GF_LooperVOiceIntegration`
7. Click **Finish**
8. Visual Studio auto-generates:
   - A `GF_LooperVOiceIntegration` entity class in `.Designer.cs`
   - A `DbSet<GF_LooperVOiceIntegration>` property on the context
9. Build the solution to verify no compile errors
10. Once done, `IVRIntegration` in `LooperVOiceModel.cs` can be refactored from raw ADO.NET to LINQ:

```csharp
using (var db = new GolflerDataModelEntities())
{
    var cfg = db.GF_LooperVOiceIntegration
        .FirstOrDefault(x => x.ClubId == clubId && !x.IsDeleted);
}
```

> **Note:** The EDMX update is additive — it adds new entities but does not delete or overwrite existing ones. Still, take a backup of the `.edmx` file before running the update on a large schema.

---

## Column Reference

| Column | Type | Nullable | Default | Notes |
|---|---|---|---|---|
| `Id` | BIGINT IDENTITY | NO | auto | Primary key |
| `ClubId` | BIGINT | NO | — | FK → GF_Courses.ID |
| `PhoneNumber` | NVARCHAR(20) | NO | — | E.164 format e.g. `+12125551234` |
| `FriendlyNumber` | NVARCHAR(20) | YES | — | Formatted e.g. `(212) 555-1234` |
| `TwilioSid` | NVARCHAR(50) | YES | — | Twilio phone number SID |
| `StripeSubscriptionId` | NVARCHAR(100) | YES | — | Stripe subscription reference |
| `WebhookUrl` | NVARCHAR(500) | YES | — | Bot webhook e.g. `https://xxx.ngrok.../ivr/club-call` |
| `Status` | NVARCHAR(20) | NO | `'active'` | `'active'` or `'released'` |
| `ActivatedAt` | DATETIME | YES | — | When number was purchased |
| `ReleasedAt` | DATETIME | YES | — | When deactivated |
| `CreatedAt` | DATETIME | NO | `GETUTCDATE()` | Row creation timestamp |
| `UpdatedAt` | DATETIME | NO | `GETUTCDATE()` | Last update timestamp |
| `IsDeleted` | BIT | NO | `0` | Soft delete — `0` active, `1` deleted |
