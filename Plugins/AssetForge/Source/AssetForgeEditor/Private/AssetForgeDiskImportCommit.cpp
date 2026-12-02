#include "AssetForgeDiskImportCommit.h"

#include "AssetRegistry/AssetRegistryModule.h"
#include "Engine/StaticMesh.h"
#include "Engine/Texture2D.h"
#include "HAL/FileManager.h"
#include "HAL/PlatformFileManager.h"
#include "Materials/MaterialInstanceConstant.h"
#include "Misc/PackageName.h"
#include "Misc/PackagePath.h"
#include "Misc/Paths.h"
#include "Misc/ScopeExit.h"
#include "Misc/ScopedSlowTask.h"
#include "UObject/Package.h"
#include "UObject/SavePackage.h"
#include "UObject/UObjectHash.h"
#include "Runtime/Launch/Resources/Version.h"

namespace
{
    IAssetRegistry& Registry()
    {
        return FModuleManager::LoadModuleChecked<FAssetRegistryModule>("AssetRegistry").Get();
    }

    bool GameDirectory(const FString& Target, FString& Directory)
    {
        if (!Target.StartsWith(TEXT("/Game/"), ESearchCase::CaseSensitive) ||
            !FPackageName::IsValidLongPackageName(Target) ||
            !FPackageName::TryConvertLongPackageNameToFilename(Target, Directory))
        {
            return false;
        }
        Directory = FPaths::ConvertRelativePathToFull(Directory);
        FPaths::NormalizeDirectoryName(Directory);
        return FPaths::IsUnderDirectory(Directory, FPaths::ConvertRelativePathToFull(FPaths::ProjectContentDir()));
    }

    void TargetPackages(const FString& Target, TArray<UPackage*>& Packages)
    {
        const FString Prefix = Target + TEXT("/");
        TArray<UObject*> Loaded;
        GetObjectsOfClass(UPackage::StaticClass(), Loaded, false);
        for (UObject* Object : Loaded)
        {
            UPackage* Package = CastChecked<UPackage>(Object);
            if (IsValid(Package) && Package->GetName().StartsWith(Prefix, ESearchCase::IgnoreCase))
            {
                Packages.Add(Package);
            }
        }
    }

    bool OnDisk(IPlatformFile& File, const FString& Directory)
    {
        return File.DirectoryExists(*Directory) ||
            File.FileExists(*(Directory + FPackageName::GetAssetPackageExtension())) ||
            File.FileExists(*(Directory + FPackageName::GetMapPackageExtension()));
    }

    bool IsPlannedAsset(const FString& Target, const UObject* Asset)
    {
        return IsValid(Asset) &&
            (Asset->IsA<UStaticMesh>() || Asset->IsA<UTexture2D>() || Asset->IsA<UMaterialInstanceConstant>()) &&
            Asset->GetOuter() == Asset->GetOutermost() &&
            Asset->GetOutermost()->GetName().Equals(Target / Asset->GetName(), ESearchCase::CaseSensitive);
    }
}

FString UAssetForgeDiskImportCommit::CheckTarget(const FString& Target)
{
    FString Directory;
    if (!GameDirectory(Target, Directory))
    {
        return TEXT("invalid");
    }
    IPlatformFile& File = FPlatformFileManager::Get().GetPlatformFile();
    TArray<FAssetData> Existing;
    TArray<UPackage*> Loaded;
    TargetPackages(Target, Loaded);
    Registry().GetAssetsByPath(FName(*Target), Existing, true);
    return OnDisk(File, Directory) || FindPackage(nullptr, *Target) || !Existing.IsEmpty() || !Loaded.IsEmpty()
        ? TEXT("occupied") : TEXT("available");
}

FString UAssetForgeDiskImportCommit::Publish(const FString& Target, const TArray<UObject*>& Assets)
{
#if !PLATFORM_WINDOWS
    return TEXT("unsupported");
#else
    FString Directory;
    if (!IsInGameThread() || Assets.IsEmpty() || !GameDirectory(Target, Directory))
    {
        return TEXT("invalid");
    }
    IPlatformFile& File = FPlatformFileManager::Get().GetPlatformFile();
    if (OnDisk(File, Directory))
    {
        return TEXT("occupied");
    }

    TMap<UPackage*, UObject*> Plan;
    for (UObject* Asset : Assets)
    {
        if (!IsPlannedAsset(Target, Asset) || Plan.Contains(Asset->GetOutermost()))
        {
            return TEXT("unexpected_assets");
        }
        Plan.Add(Asset->GetOutermost(), Asset);
    }

    TArray<UPackage*> Loaded;
    TargetPackages(Target, Loaded);
    if (Loaded.Num() != Plan.Num() || Loaded.ContainsByPredicate([&Plan](UPackage* Package)
        { return !Plan.Contains(Package) || FPackageName::DoesPackageExist(Package->GetName()); }))
    {
        return TEXT("unexpected_assets");
    }

    const FString Parent = FPaths::GetPath(Directory);
    if (!File.CreateDirectoryTree(*Parent))
    {
        return TEXT("cannot_stage");
    }
    const FString StageRoot = FPaths::ConvertRelativePathToFull(FPaths::ProjectSavedDir() / TEXT("AssetForge/DiskImport"));
    const FString Stage = StageRoot / FGuid::NewGuid().ToString(EGuidFormats::Digits);
    if (!FPaths::IsUnderDirectory(Stage, StageRoot) || StageRoot.Contains(TEXT("/../")) ||
        File.DirectoryExists(*Stage) || !File.CreateDirectoryTree(*Stage))
    {
        return TEXT("cannot_stage");
    }
    ON_SCOPE_EXIT
    {
        if (File.DirectoryExists(*Stage))
        {
            File.DeleteDirectoryRecursively(*Stage);
        }
    };

    FScopedSlowTask Progress(Assets.Num() + 1, NSLOCTEXT("AssetForge", "DiskCommit", "正在保存本批资产"));
    Progress.MakeDialog(true);
    FSavePackageArgs Args;
    Args.TopLevelFlags = RF_Public | RF_Standalone;
    Args.SaveFlags = SAVE_KeepDirty | SAVE_NoError;
    for (UObject* Asset : Assets)
    {
        if (Progress.ShouldCancel())
        {
            return TEXT("cancelled");
        }
        Progress.EnterProgressFrame(1, FText::FromString(Asset->GetName()));
        const FString Filename = Stage / (Asset->GetName() + FPackageName::GetAssetPackageExtension());
        if (!UPackage::SavePackage(Asset->GetOutermost(), Asset, *Filename, Args) ||
            !File.FileExists(*Filename))
        {
            return TEXT("save_failed");
        }
    }
    if (Progress.ShouldCancel())
    {
        return TEXT("cancelled");
    }

    Progress.EnterProgressFrame(1);
    // Windows MoveFileW rejects cross-volume directory moves and existing destinations.
    if (OnDisk(File, Directory) || !File.MoveFile(*Directory, *Stage))
    {
        return TEXT("publish_failed");
    }

    bool bRefreshed = true;
    for (UObject* Asset : Assets)
    {
        UPackage* Package = Asset->GetOutermost();
        FPackagePath PackagePath;
        if (FPackageName::DoesPackageExist(FPackagePath::FromLocalPath(
            Directory / (Asset->GetName() + FPackageName::GetAssetPackageExtension())), &PackagePath))
        {
            Package->SetLoadedPath(PackagePath);
        }
        else
        {
            bRefreshed = false;
        }
        Package->ClearDirtyFlag();
    }
    Registry().ScanPathsSynchronous({Target}, true);
    return bRefreshed ? TEXT("published") : TEXT("published_needs_refresh");
#endif
}

bool UAssetForgeDiskImportCommit::Discard(const FString& Target, const TArray<UObject*>& Assets,
                                         const TArray<FString>& AttemptedPackages)
{
    FString Directory;
    if (!IsInGameThread() || !GameDirectory(Target, Directory))
    {
        return false;
    }
    const FString Prefix = Target + TEXT("/");
    TSet<UPackage*> Packages;
    TSet<UObject*> Own;
    bool bClean = true;
    for (UObject* Asset : Assets)
    {
        if (!IsValid(Asset) || !Asset->GetOutermost()->GetName().StartsWith(Prefix, ESearchCase::CaseSensitive))
        {
            bClean = false;
            continue;
        }
        Packages.Add(Asset->GetOutermost());
        Own.Add(Asset);
    }
    for (const FString& Name : AttemptedPackages)
    {
        if (!Name.StartsWith(Prefix, ESearchCase::CaseSensitive) || !FPackageName::IsValidLongPackageName(Name))
        {
            bClean = false;
            continue;
        }
        if (UPackage* Package = FindPackage(nullptr, *Name))
        {
            Packages.Add(Package);
        }
    }
    for (UPackage* Package : Packages)
    {
        TArray<UObject*> Objects;
#if ENGINE_MAJOR_VERSION == 5 && ENGINE_MINOR_VERSION < 8
        GetObjectsWithOuter(Package, Objects, false);
#else
        GetObjectsWithOuter(Package, Objects, EGetObjectsFlags::None);
#endif
        if (FPackageName::DoesPackageExist(Package->GetName()) ||
            Objects.ContainsByPredicate([&Own](UObject* Object) { return Object->IsAsset() && !Own.Contains(Object); }))
        {
            bClean = false;
            continue;
        }
        for (UObject* Object : Objects)
        {
            if (Object->IsAsset())
            {
                Registry().AssetDeleted(Object);
            }
            Object->ClearFlags(RF_Public | RF_Standalone | RF_Transactional);
            Object->MarkAsGarbage();
        }
        const FString Trash = TEXT("/Temp/AssetForgeDiscard_") + FGuid::NewGuid().ToString(EGuidFormats::Digits);
        if (!Package->Rename(*Trash, nullptr, REN_DontCreateRedirectors | REN_NonTransactional))
        {
            bClean = false;
        }
        Package->ClearDirtyFlag();
        Package->MarkAsGarbage();
    }
    TArray<UPackage*> Remaining;
    TargetPackages(Target, Remaining);
    return bClean && Remaining.IsEmpty();
}
