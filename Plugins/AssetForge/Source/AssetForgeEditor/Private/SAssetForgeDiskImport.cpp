#include "SAssetForgeDiskImport.h"

#include "ContentBrowserModule.h"
#include "DesktopPlatformModule.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Framework/Application/SlateApplication.h"
#include "Framework/MultiBox/MultiBoxBuilder.h"
#include "IContentBrowserSingleton.h"
#include "IDesktopPlatform.h"
#include "Input/DragAndDrop.h"
#include "Misc/Paths.h"
#include "Policies/CondensedJsonPrintPolicy.h"
#include "Modules/ModuleManager.h"
#include "Rendering/DrawElements.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Styling/AppStyle.h"
#include "Styling/StyleColors.h"
#include "SAssetForgeReview.h"
#include "Widgets/Input/SButton.h"
#include "Widgets/Input/SComboButton.h"
#include "Widgets/Input/SEditableTextBox.h"
#include "Widgets/Layout/SBorder.h"
#include "Widgets/Layout/SBox.h"
#include "Widgets/Layout/SExpandableArea.h"
#include "Widgets/Layout/SScrollBox.h"
#include "Widgets/Layout/SWrapBox.h"
#include "Widgets/SBoxPanel.h"
#include "Widgets/Text/STextBlock.h"

#define LOCTEXT_NAMESPACE "AssetForgeDiskImport"

namespace
{
using FObject = TSharedPtr<FJsonObject>;
using FItems = TArray<TSharedPtr<FJsonValue>>;

FString Text(const FObject& Object, const TCHAR* Key)
{
    FString Result;
    if (Object)
    {
        Object->TryGetStringField(Key, Result);
    }
    return Result;
}

FObject ObjectField(const FObject& Object, const TCHAR* Key)
{
    const FObject* Value = nullptr;
    return Object && Object->TryGetObjectField(Key, Value) ? *Value : nullptr;
}

const FItems& Items(const FObject& Object, const TCHAR* Key)
{
    static const FItems Empty;
    const FItems* Value = nullptr;
    return Object && Object->TryGetArrayField(Key, Value) ? *Value : Empty;
}

bool Flag(const FObject& Object, const TCHAR* Key)
{
    bool bValue = false;
    return Object && Object->TryGetBoolField(Key, bValue) && bValue;
}

int32 Count(const FObject& Object, const TCHAR* Key)
{
    int32 Value = 0;
    if (Object)
    {
        Object->TryGetNumberField(Key, Value);
    }
    return Value;
}

FString Serialize(const TSharedRef<FJsonObject>& Object)
{
    FString Output;
    FJsonSerializer::Serialize(Object, TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Output));
    return Output;
}

TSharedRef<STextBlock> Label(const FText& Value, const FName Style = TEXT("NormalText"))
{
    return SNew(STextBlock)
        .Text(Value)
        .TextStyle(&FAppStyle::Get(), Style)
        .AutoWrapText(true)
        .WrappingPolicy(ETextWrappingPolicy::AllowPerCharacterWrapping);
}

TSharedRef<STextBlock> Label(const FString& Value, const FName Style = TEXT("NormalText"))
{
    return Label(FText::FromString(Value), Style);
}

FSlateColor OutcomeColor(const FString& Severity)
{
    if (Severity == TEXT("error") || Severity == TEXT("blocked"))
    {
        return FStyleColors::Error;
    }
    if (!Severity.IsEmpty())
    {
        return FStyleColors::Warning;
    }
    return FSlateColor(FLinearColor(0.32f, 0.49f, 0.43f, 1.0f));
}

FText ProfileLabel(const FString& Name)
{
    static const TMap<FString, FText> Labels
    {
        {TEXT("Props_Opaque_PainterUE_ARM"), LOCTEXT("ProfileOpaqueArm", "不透明道具（Painter ARM）")},
        {TEXT("Props_Opaque_PBR"), LOCTEXT("ProfileOpaquePbr", "不透明道具（PBR ORM）")},
        {TEXT("Props_Masked_PainterUE_ARM"), LOCTEXT("ProfileMasked", "镂空道具（Painter ARM）")},
        {TEXT("Props_Translucent_PainterUE_ARM"), LOCTEXT("ProfileTranslucent", "透明道具（Painter ARM）")},
        {TEXT("Environment_Opaque_PainterUE_ARM"), LOCTEXT("ProfileEnvironment", "不透明场景资产（Painter ARM）")},
        {TEXT("Environment_Masked_PainterUE_ARM"), LOCTEXT("ProfileEnvironmentMasked", "镂空场景资产（Painter ARM）")},
        {TEXT("Character_Basic_PainterUE_ARM"), LOCTEXT("ProfileCharacter", "角色材质（Painter ARM）")},
        {TEXT("Emissive_Surface_PainterUE"), LOCTEXT("ProfileEmissive", "自发光表面（Painter）")}
    };
    const FText* LabelText = Labels.Find(Name);
    return LabelText ? *LabelText : FText::FromString(Name);
}

int32 SeverityRank(const FObject& Issue)
{
    const FString Severity = Text(Issue, TEXT("severity"));
    if (Severity == TEXT("error") || Severity == TEXT("blocked"))
    {
        return 0;
    }
    return Severity == TEXT("warning") ? 2 : 1;
}

class SDiskDropZone : public SCompoundWidget
{
public:
    DECLARE_DELEGATE_OneParam(FOnFiles, const TArray<FString>&);

    SLATE_BEGIN_ARGS(SDiskDropZone) {}
        SLATE_DEFAULT_SLOT(FArguments, Content)
        SLATE_EVENT(FOnFiles, OnFiles)
    SLATE_END_ARGS()

    void Construct(const FArguments& InArgs)
    {
        OnFiles = InArgs._OnFiles;
        ChildSlot
        [
            SNew(SBorder)
            .BorderImage(FAppStyle::GetBrush("ToolPanel.DarkGroupBorder"))
            .HAlign(HAlign_Center)
            .VAlign(VAlign_Center)
            .Padding(FMargin(16, 20))
            [
                InArgs._Content.Widget
            ]
        ];
    }

private:
    FReply OnDragOver(const FGeometry&, const FDragDropEvent& Event) override
    {
        const auto Drag = Event.GetOperationAs<FExternalDragOperation>();
        return Drag && Drag->HasFiles() ? FReply::Handled() : FReply::Unhandled();
    }

    FReply OnDrop(const FGeometry&, const FDragDropEvent& Event) override
    {
        const auto Drag = Event.GetOperationAs<FExternalDragOperation>();
        if (!Drag || !Drag->HasFiles())
        {
            return FReply::Unhandled();
        }
        OnFiles.ExecuteIfBound(Drag->GetFiles());
        return FReply::Handled();
    }

    int32 OnPaint(const FPaintArgs& Args, const FGeometry& Geometry, const FSlateRect& CullingRect,
        FSlateWindowElementList& Elements, int32 Layer, const FWidgetStyle& Style, bool bParentEnabled) const override
    {
        const int32 ContentLayer = SCompoundWidget::OnPaint(Args, Geometry, CullingRect, Elements, Layer, Style, bParentEnabled);
        const FVector2f Size(Geometry.GetLocalSize());
        const FLinearColor Tint = FStyleColors::Foreground.GetColor(Style).CopyWithNewOpacity(0.24f);
        const FSlateBrush* Brush = FAppStyle::GetBrush("WhiteBrush");
        const auto Stroke = [&](const FVector2f& Position, const FVector2f& Extent)
        {
            FSlateDrawElement::MakeBox(Elements, ContentLayer + 1,
                Geometry.ToPaintGeometry(Extent, FSlateLayoutTransform(Position)), Brush, ESlateDrawEffect::None, Tint);
        };
        constexpr float Inset = 2.0f;
        constexpr float Dash = 5.0f;
        constexpr float Spacing = 10.0f;
        for (float X = Inset; X + Dash <= Size.X - Inset; X += Spacing)
        {
            Stroke(FVector2f(X, Inset), FVector2f(Dash, 1));
            Stroke(FVector2f(X, Size.Y - Inset - 1), FVector2f(Dash, 1));
        }
        for (float Y = Inset; Y + Dash <= Size.Y - Inset; Y += Spacing)
        {
            Stroke(FVector2f(Inset, Y), FVector2f(1, Dash));
            Stroke(FVector2f(Size.X - Inset - 1, Y), FVector2f(1, Dash));
        }
        return ContentLayer + 1;
    }

    FOnFiles OnFiles;
};
}

void SAssetForgeDiskImport::Construct(const FArguments& InArgs)
{
    OnAction = InArgs._OnAction;
    ChildSlot
    [
        SNew(SScrollBox)
        + SScrollBox::Slot().HAlign(HAlign_Center).Padding(FMargin(18, 14))
        [
            SNew(SBox).WidthOverride(840).MaxDesiredWidth(840)
            [
                SAssignNew(Content, SBox)
            ]
        ]
    ];
    Rebuild();
}

void SAssetForgeDiskImport::Open()
{
    if (!bImporting)
    {
        Run(TEXT("open"));
    }
}

void SAssetForgeDiskImport::Run(const FString& Action, const TSharedRef<FJsonObject>& Payload)
{
    FString Error;
    const auto Next = OnAction.IsBound() ? OnAction.Execute(Action, Serialize(Payload), Error) : nullptr;
    if (Next)
    {
        BridgeMessage.Reset();
        View = Next;
        if (Items(View, TEXT("files")).IsEmpty())
        {
            bExpanded = false;
        }
    }
    else
    {
        BridgeMessage = Error.IsEmpty() ? LOCTEXT("NoResult", "暂时无法读取导入状态，请重新打开此页。").ToString() : Error;
    }
    if (!bImporting)
    {
        Rebuild();
    }
}

void SAssetForgeDiskImport::Run(const FString& Action)
{
    Run(Action, MakeShared<FJsonObject>());
}

void SAssetForgeDiskImport::Update(const FString& Action, const FString& Id, const FString& Key, const FString& Value)
{
    const auto Payload = MakeShared<FJsonObject>();
    if (!Id.IsEmpty())
    {
        Payload->SetStringField(TEXT("id"), Id);
    }
    if (!Key.IsEmpty())
    {
        Payload->SetStringField(Key, Value);
    }
    Run(Action, Payload);
}

void SAssetForgeDiskImport::AddFiles(const TArray<FString>& Paths)
{
    if (Paths.IsEmpty() || bImporting)
    {
        return;
    }

    FItems Files;
    Files.Reserve(Paths.Num());
    for (const FString& Path : Paths)
    {
        Files.Add(MakeShared<FJsonValueString>(Path));
    }

    const auto Payload = MakeShared<FJsonObject>();
    Payload->SetArrayField(TEXT("paths"), MoveTemp(Files));
    Run(TEXT("add_files"), Payload);
}

FReply SAssetForgeDiskImport::ChooseFiles()
{
    IDesktopPlatform* Platform = FDesktopPlatformModule::Get();
    if (!Platform)
    {
        BridgeMessage = LOCTEXT("NoPicker", "文件选择器暂不可用，可以把文件拖到此处。").ToString();
        Rebuild();
        return FReply::Handled();
    }

    TArray<FString> Paths;
    const void* ParentWindow = FSlateApplication::Get().FindBestParentWindowHandleForDialogs(SharedThis(this));
    if (Platform->OpenFileDialog(ParentWindow, LOCTEXT("SelectTitle", "选择模型或贴图").ToString(), FPaths::ProjectDir(), TEXT(""),
        TEXT("模型与贴图 (*.fbx;*.png;*.tga)|*.fbx;*.png;*.tga|所有文件 (*.*)|*.*"), EFileDialogFlags::Multiple, Paths))
    {
        AddFiles(Paths);
    }
    return FReply::Handled();
}

FReply SAssetForgeDiskImport::BeginImport()
{
    const FString Token = Text(View, TEXT("token"));
    if (bImporting || !BridgeMessage.IsEmpty() || !Flag(View, TEXT("can_import")) || Token.IsEmpty())
    {
        return FReply::Handled();
    }

    bImporting = true;
    Rebuild();
    RegisterActiveTimer(0.03f, FWidgetActiveTimerDelegate::CreateSPLambda(this,
        [this, Token](double, float)
        {
            const auto Payload = MakeShared<FJsonObject>();
            Payload->SetStringField(TEXT("token"), Token);
            Run(TEXT("import"), Payload);
            bImporting = false;
            Rebuild();
            return EActiveTimerReturnType::Stop;
        }));
    return FReply::Handled();
}

FReply SAssetForgeDiskImport::OpenReview()
{
    if (const auto Receipt = ObjectField(View, TEXT("receipt")))
    {
        AssetForgeReview::OpenImported(Serialize(Receipt.ToSharedRef()));
    }
    return FReply::Handled();
}

TSharedRef<SWidget> SAssetForgeDiskImport::PresetMenu()
{
    const auto Preset = ObjectField(View, TEXT("preset"));
    const FString Current = Text(Preset, TEXT("color_16"));
    const FString CurrentProfile = Text(Preset, TEXT("name"));
    const auto Body = SNew(SVerticalBox)
        + SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 8)
        [
            Label(LOCTEXT("PresetHeading", "静态道具 · 贴图交付规范"), TEXT("DetailsView.CategoryTextStyle"))
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 3)
        [
            Label(LOCTEXT("PresetColor", "底色和常规自发光  ·  每通道 8 位，sRGB"), TEXT("SmallText"))
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 3)
        [
            Label(LOCTEXT("PresetData", "粗糙度、金属度、AO 和 ORM  ·  每通道 8 位，线性"), TEXT("SmallText"))
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 3)
        [
            Label(LOCTEXT("PresetNormal", "法线  ·  每通道 8 / 16 位，法线压缩"), TEXT("SmallText"))
        ]
        + SVerticalBox::Slot().AutoHeight().Padding(0, 0, 0, 10)
        [
            Label(LOCTEXT("PresetHeight", "高度和置换  ·  单通道 16 位，线性"), TEXT("SmallText"))
        ];

    FMenuBuilder Menu(true, nullptr);
    Menu.BeginSection(TEXT("TextureProfile"), LOCTEXT("PresetProfiles", "材质规范"));
    for (const auto& Value : Items(Preset, TEXT("options")))
    {
        const FString Profile = Value->AsString();
        Menu.AddMenuEntry(ProfileLabel(Profile), FText::GetEmpty(), FSlateIcon(),
            FUIAction(FExecuteAction::CreateLambda([this, Profile]()
            {
                Update(TEXT("set_preset"), {}, TEXT("name"), Profile);
            }), FCanExecuteAction(), FIsActionChecked::CreateLambda([CurrentProfile, Profile]()
            {
                return CurrentProfile == Profile;
            })), NAME_None, EUserInterfaceActionType::RadioButton);
    }
    Menu.EndSection();
    Menu.BeginSection(TEXT("TextureColorDepth"), LOCTEXT("PresetColorDepth", "高位深颜色图"));
    Menu.AddMenuEntry(LOCTEXT("PresetWarn", "16 位颜色图 · 提醒"),
        LOCTEXT("PresetWarnTip", "确认原图的颜色编码后可以导入。"), FSlateIcon(),
        FUIAction(FExecuteAction::CreateLambda([this]() { Update(TEXT("set_preset"), {}, TEXT("color_16"), TEXT("warning")); }),
            FCanExecuteAction(), FIsActionChecked::CreateLambda([Current]() { return Current != TEXT("error"); })),
        NAME_None, EUserInterfaceActionType::RadioButton);
    Menu.AddMenuEntry(LOCTEXT("PresetBlock", "16 位颜色图 · 拦截"),
        LOCTEXT("PresetBlockTip", "先重新导出为每通道 8 位。"), FSlateIcon(),
        FUIAction(FExecuteAction::CreateLambda([this]() { Update(TEXT("set_preset"), {}, TEXT("color_16"), TEXT("error")); }),
            FCanExecuteAction(), FIsActionChecked::CreateLambda([Current]() { return Current == TEXT("error"); })),
        NAME_None, EUserInterfaceActionType::RadioButton);
    Menu.EndSection();
    Body->AddSlot().AutoHeight()[Menu.MakeWidget()];

    return SNew(SBorder)
        .BorderImage(FAppStyle::GetBrush("Menu.Background"))
        .Padding(12)
        [
            SNew(SBox).WidthOverride(290)
            [
                Body
            ]
        ];
}

TSharedRef<SWidget> SAssetForgeDiskImport::TargetPicker()
{
    FPathPickerConfig Config;
    Config.DefaultPath = Text(View, TEXT("target_parent"));
    Config.bAllowContextMenu = false;
    Config.bAllowReadOnlyFolders = false;
    Config.bShowFavorites = false;
    Config.OnPathSelected = FOnPathSelected::CreateLambda([this](const FString& Path)
    {
        FSlateApplication::Get().DismissAllMenus();
        Update(TEXT("set_target"), {}, TEXT("path"), Path);
    });
    return SNew(SBox).WidthOverride(280).HeightOverride(280)
    [
        FModuleManager::LoadModuleChecked<FContentBrowserModule>("ContentBrowser").Get().CreatePathPicker(Config)
    ];
}

TSharedRef<SWidget> SAssetForgeDiskImport::Overview()
{
    const int32 MeshCount = Count(View, TEXT("mesh_count"));
    const int32 TextureCount = Count(View, TEXT("texture_count"));
    const bool bHasIssues = !Items(View, TEXT("issues")).IsEmpty();
    FText Outcome = LOCTEXT("OverviewPassed", "通过预检");
    if (bHasIssues)
    {
        Outcome = Flag(View, TEXT("can_import"))
            ? LOCTEXT("OverviewWarnings", "有提醒 · 可以导入")
            : LOCTEXT("OverviewIssues", "有待处理项");
    }
    const FText Summary = FText::Format(LOCTEXT("OverviewCounts", "{0} 个模型 · {1} 张贴图 · {2}"),
        MeshCount, TextureCount, Outcome);
    const auto Body = SNew(SVerticalBox);
    const FString MeshSummary = Text(View, TEXT("mesh_summary"));
    if (!MeshSummary.IsEmpty())
    {
        Body->AddSlot().AutoHeight().Padding(0, 0, 0, 7)
        [
            SNew(SBorder).BorderImage(FAppStyle::GetBrush("DetailsView.GridLine")).Padding(FMargin(9, 6))
            [
                Label(MeshSummary)
            ]
        ];
    }

    const auto Chips = SNew(SWrapBox).UseAllottedSize(true).InnerSlotPadding(FVector2D(5, 5));
    for (const auto& Value : Items(View, TEXT("groups")))
    {
        const FObject Group = Value->AsObject();
        const int32 TextureTotal = Items(Group, TEXT("items")).Num();
        const FText Caption = FText::Format(LOCTEXT("TextureGroupChip", "{0} · {1} · {2} 张"),
            FText::FromString(Text(Group, TEXT("label"))), FText::FromString(Text(Group, TEXT("summary"))), TextureTotal);
        Chips->AddSlot()
        [
            SNew(SBorder).BorderImage(FAppStyle::GetBrush("DetailsView.GridLine")).Padding(FMargin(7, 4))
            [
                Label(Caption, TEXT("SmallText"))
            ]
        ];
    }
    if (Chips->GetChildren()->Num() > 0)
    {
        Body->AddSlot().AutoHeight().Padding(0, 0, 0, 8)[Chips];
    }

    Body->AddSlot().AutoHeight().Padding(0, 3, 0, 4)
    [
        Label(LOCTEXT("FileNames", "原文件 → 导入名称"), TEXT("SmallText.Subdued"))
    ];
    for (const auto& Value : Items(View, TEXT("files")))
    {
        const FObject File = Value->AsObject();
        const FString Id = Text(File, TEXT("id"));
        const FString Source = Text(File, TEXT("source_name"));
        const FString Destination = Text(File, TEXT("name"));
        const FText FileNames = FText::Format(LOCTEXT("FileNamePair", "{0} → {1}"),
            FText::FromString(Source), FText::FromString(Destination));
        Body->AddSlot().AutoHeight().Padding(0, 0, 0, 3)
        [
            SNew(SHorizontalBox)
            + SHorizontalBox::Slot().FillWidth(1).VAlign(VAlign_Center)
            [
                Label(FileNames, TEXT("SmallText"))
            ]
            + SHorizontalBox::Slot().AutoWidth().Padding(8, 0, 0, 0).VAlign(VAlign_Center)
            [
                SNew(SButton).Tag(FName(*(TEXT("DiskImport.Remove.") + Id)))
                .ButtonStyle(FAppStyle::Get(), "SimpleButton")
                .Text(LOCTEXT("RemoveListedFile", "移除"))
                .ToolTipText(FText::Format(LOCTEXT("RemoveListedFileTip", "将「{0}」移出本批"), FText::FromString(Source)))
                .IsEnabled(!bImporting)
                .OnClicked_Lambda([this, Id]()
                {
                    Update(TEXT("remove_file"), Id);
                    return FReply::Handled();
                })
            ]
        ];
    }

    const auto Marker = Label(LOCTEXT("OverviewDot", "●"), TEXT("SmallText"));
    Marker->SetColorAndOpacity(bHasIssues ? FStyleColors::Warning : OutcomeColor(FString()));
    return SNew(SExpandableArea)
        .Tag(TEXT("DiskImport.Overview"))
        .InitiallyCollapsed(!bExpanded)
        .OnAreaExpansionChanged_Lambda([this](bool bIsExpanded) { bExpanded = bIsExpanded; })
        .BorderImage(FAppStyle::GetBrush("DetailsView.CategoryTop"))
        .BodyBorderImage(FAppStyle::GetBrush("ToolPanel.GroupBorder"))
        .HeaderPadding(FMargin(9, 7))
        .Padding(FMargin(9, 7))
        .HeaderContent()
        [
            SNew(SHorizontalBox)
            + SHorizontalBox::Slot().AutoWidth().Padding(0, 0, 7, 0).VAlign(VAlign_Center)
            [
                Marker
            ]
            + SHorizontalBox::Slot().FillWidth(1)
            [
                Label(Summary, TEXT("DetailsView.CategoryTextStyle"))
            ]
        ]
        .BodyContent()
        [
            Body
        ];
}

TSharedRef<SWidget> SAssetForgeDiskImport::IssueCard(const TSharedPtr<FJsonObject>& Issue)
{
    const FString Id = Text(Issue, TEXT("file_id"));
    const FString Name = Text(Issue, TEXT("name"));
    FString Message = Text(Issue, TEXT("message"));
    const FString Action = Text(Issue, TEXT("action"));
    if (Action == TEXT("confirm_channels"))
    {
        FString Mapping = Text(Issue, TEXT("action_label"));
        Mapping.RemoveFromStart(TEXT("确认 "));
        if (!Mapping.IsEmpty())
        {
            Message += TEXT("\n") + FText::Format(LOCTEXT("ChannelMapping", "项目规范为 {0}。"),
                FText::FromString(Mapping)).ToString();
        }
    }
    const FString Severity = Text(Issue, TEXT("severity"));
    const auto Body = SNew(SVerticalBox);
    const auto Caption = Label(Name.IsEmpty() ? LOCTEXT("IssueUntitled", "导入设置").ToString() : Name,
        TEXT("DetailsView.CategoryTextStyle"));
    const auto Marker = Label(LOCTEXT("IssueDot", "●"), TEXT("SmallText"));
    Marker->SetColorAndOpacity(OutcomeColor(Severity));
    const FText SeverityLabel = SeverityRank(Issue) == 0 ? LOCTEXT("Blocked", "阻断")
        : (Severity == TEXT("warning") ? LOCTEXT("Warning", "提醒") : LOCTEXT("Unknown", "待确认"));
    Body->AddSlot().AutoHeight().Padding(0, 0, 0, 3)
    [
        SNew(SHorizontalBox)
        + SHorizontalBox::Slot().AutoWidth().Padding(0, 0, 7, 0).VAlign(VAlign_Center)[Marker]
        + SHorizontalBox::Slot().FillWidth(1)[Caption]
        + SHorizontalBox::Slot().AutoWidth().Padding(8, 0, 0, 0).VAlign(VAlign_Center)
        [
            Label(SeverityLabel, TEXT("SmallText.Subdued"))
        ]
    ];
    Body->AddSlot().AutoHeight()[Label(Message, TEXT("NormalText.Subdued"))];

    const auto Actions = SNew(SWrapBox).UseAllottedSize(true).InnerSlotPadding(FVector2D(7, 3));
    if (Action == TEXT("set_role") || Action == TEXT("set_encoding"))
    {
        const bool bIsRole = Action == TEXT("set_role");
        const FItems Options = Items(Issue, TEXT("role_options"));
        Actions->AddSlot()
        [
            SNew(SComboButton).IsEnabled(!bImporting)
            .OnGetMenuContent_Lambda([this, Id, Options, bIsRole]()
            {
                FMenuBuilder Menu(true, nullptr);
                if (bIsRole)
                {
                    for (const auto& Value : Options)
                    {
                        const FObject Option = Value->AsObject();
                        const FString Role = Text(Option, TEXT("value"));
                        Menu.AddMenuEntry(FText::FromString(Text(Option, TEXT("label"))), FText::GetEmpty(), FSlateIcon(),
                            FUIAction(FExecuteAction::CreateLambda([this, Id, Role]()
                            {
                                Update(TEXT("set_role"), Id, TEXT("role"), Role);
                            })));
                    }
                }
                else
                {
                    Menu.AddMenuEntry(LOCTEXT("SourceSrgb", "原图是 sRGB 编码"), FText::GetEmpty(), FSlateIcon(),
                        FUIAction(FExecuteAction::CreateLambda([this, Id]()
                        {
                            Update(TEXT("set_encoding"), Id, TEXT("encoding"), TEXT("srgb"));
                        })));
                    Menu.AddMenuEntry(LOCTEXT("SourceLinear", "原图是线性编码"), FText::GetEmpty(), FSlateIcon(),
                        FUIAction(FExecuteAction::CreateLambda([this, Id]()
                        {
                            Update(TEXT("set_encoding"), Id, TEXT("encoding"), TEXT("linear"));
                        })));
                }
                return Menu.MakeWidget();
            })
            .ButtonContent()
            [
                SNew(STextBlock).Text(bIsRole ? LOCTEXT("ConfirmRole", "确认用途") : LOCTEXT("ConfirmEncoding", "确认编码"))
            ]
        ];
    }
    else if (Action == TEXT("confirm_channels"))
    {
        Actions->AddSlot()
        [
            SNew(SButton)
            .Text(LOCTEXT("ConfirmChannels", "确认通道"))
            .IsEnabled(!bImporting)
            .OnClicked_Lambda([this, Id]()
            {
                Update(TEXT("confirm_channels"), Id);
                return FReply::Handled();
            })
        ];
    }
    else if (Action == TEXT("set_target"))
    {
        Actions->AddSlot()
        [
            SNew(SComboButton).IsEnabled(!bImporting)
            .OnGetMenuContent(this, &SAssetForgeDiskImport::TargetPicker)
            .ButtonContent()[SNew(STextBlock).Text(LOCTEXT("FixTarget", "另选位置"))]
        ];
    }
    else if (Action == TEXT("set_name"))
    {
        const auto Edit = SNew(SEditableTextBox)
            .HintText(LOCTEXT("NameHint", "新资产名称"))
            .Text(FText::FromString(Text(Issue, TEXT("suggested_name"))));
        Actions->AddSlot()
        [
            SNew(SBox).WidthOverride(150)[Edit]
        ];
        Actions->AddSlot()
        [
            SNew(SButton).Text(LOCTEXT("Rename", "改名")).IsEnabled(!bImporting)
            .OnClicked_Lambda([this, Id, Edit]()
            {
                Update(TEXT("set_name"), Id, TEXT("name"), Edit->GetText().ToString());
                return FReply::Handled();
            })
        ];
    }
    if (!Id.IsEmpty())
    {
        Actions->AddSlot()
        [
            SNew(SButton).ButtonStyle(FAppStyle::Get(), "SimpleButton")
            .Text(LOCTEXT("Remove", "移除此文件"))
            .IsEnabled(!bImporting)
            .OnClicked_Lambda([this, Id]()
            {
                Update(TEXT("remove_file"), Id);
                return FReply::Handled();
            })
        ];
    }
    if (Actions->GetChildren()->Num() > 0)
    {
        Body->AddSlot().AutoHeight().Padding(0, 6, 0, 0)[Actions];
    }

    return SNew(SBorder).BorderImage(FAppStyle::GetBrush("ToolPanel.GroupBorder")).Padding(FMargin(10, 8))
    [
        Body
    ];
}

void SAssetForgeDiskImport::Rebuild()
{
    const auto Receipt = ObjectField(View, TEXT("receipt"));
    const bool bHasFiles = Count(View, TEXT("mesh_count")) > 0 || Count(View, TEXT("texture_count")) > 0
        || !Items(View, TEXT("issues")).IsEmpty();
    const bool bHasReceipt = Receipt && !Text(Receipt, TEXT("receipt")).IsEmpty();
    const bool bHasDraft = bHasFiles && !bHasReceipt;
    const auto Page = SNew(SVerticalBox)
        + SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Right).Padding(0, 0, 0, 8)
        [
            SNew(SComboButton).Tag(TEXT("DiskImport.Preset"))
            .ButtonStyle(&FAppStyle::Get().GetWidgetStyle<FButtonStyle>("SimpleButton"))
            .IsEnabled(!bImporting)
            .OnGetMenuContent(this, &SAssetForgeDiskImport::PresetMenu)
            .ButtonContent()[SNew(STextBlock).Text(LOCTEXT("Preset", "规范预设"))
                .TextStyle(&FAppStyle::Get(), "SmallText.Subdued")]
        ];

    if (!bHasReceipt)
    {
        Page->AddSlot().AutoHeight().Padding(0, 0, 0, 12)
        [
            SNew(SDiskDropZone).OnFiles(SDiskDropZone::FOnFiles::CreateSP(this, &SAssetForgeDiskImport::AddFiles))
            [
                SNew(SVerticalBox)
                + SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)
                [
                    Label(bHasDraft ? LOCTEXT("DropMore", "拖入更多文件") : LOCTEXT("Drop", "拖入静态模型或贴图"),
                        TEXT("DetailsView.CategoryTextStyle"))
                ]
                + SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center).Padding(0, 4, 0, 9)
                [
                    Label(LOCTEXT("DropHint", "最多一个 FBX，可与多张 PNG、TGA 一起选择"), TEXT("SmallText.Subdued"))
                ]
                + SVerticalBox::Slot().AutoHeight().HAlign(HAlign_Center)
                [
                    SNew(SButton).Tag(TEXT("DiskImport.ChooseFiles"))
                    .ButtonStyle(FAppStyle::Get(), bHasDraft ? "Button" : "PrimaryButton")
                    .IsEnabled(!bImporting)
                    .Text(bHasDraft ? LOCTEXT("ChooseMore", "添加文件") : LOCTEXT("Choose", "选择文件"))
                    .OnClicked(this, &SAssetForgeDiskImport::ChooseFiles)
                ]
            ]
        ];
    }

    if (bHasDraft)
    {
        TArray<FObject> Issues;
        for (const auto& Value : Items(View, TEXT("issues")))
        {
            Issues.Add(Value->AsObject());
        }
        Issues.StableSort([](const FObject& A, const FObject& B) { return SeverityRank(A) < SeverityRank(B); });
        if (!Issues.IsEmpty())
        {
            const auto Remaining = SNew(SVerticalBox);
            for (int32 Index = 0; Index < Issues.Num(); ++Index)
            {
                const auto Card = IssueCard(Issues[Index]);
                if (Index < 4)
                {
                    Page->AddSlot().AutoHeight().Padding(0, 0, 0, 6)[Card];
                }
                else
                {
                    Remaining->AddSlot().AutoHeight().Padding(0, 0, 0, 5)[Card];
                }
            }
            if (Issues.Num() > 4)
            {
                Page->AddSlot().AutoHeight().Padding(0, 0, 0, 8)
                [
                    SNew(SExpandableArea).InitiallyCollapsed(true)
                    .BorderImage(FAppStyle::GetBrush("DetailsView.CategoryTop"))
                    .AreaTitle(FText::Format(LOCTEXT("MoreIssues", "其余 {0} 项待处理"), Issues.Num() - 4))
                    .BodyContent()[Remaining]
                ];
            }
        }

        Page->AddSlot().AutoHeight().Padding(0, 0, 0, 10)[Overview()];

        const auto Buttons = SNew(SWrapBox).UseAllottedSize(true).InnerSlotPadding(FVector2D(8, 5))
            + SWrapBox::Slot()
            [
                SNew(SComboButton).Tag(TEXT("DiskImport.Target"))
                .IsEnabled(!bImporting)
                .OnGetMenuContent(this, &SAssetForgeDiskImport::TargetPicker)
                .ButtonContent()[SNew(STextBlock).Text(LOCTEXT("ChangeTarget", "更改"))]
            ]
            + SWrapBox::Slot()
            [
                SNew(SButton).Tag(TEXT("DiskImport.Confirm"))
                .ButtonStyle(FAppStyle::Get(), "PrimaryButton")
                .IsEnabled(!bImporting && BridgeMessage.IsEmpty() && Flag(View, TEXT("can_import")) && !Text(View, TEXT("token")).IsEmpty())
                .Text(bImporting ? LOCTEXT("ImportingButton", "正在导入…") : LOCTEXT("ConfirmImport", "确认导入"))
                .OnClicked(this, &SAssetForgeDiskImport::BeginImport)
            ];

        Page->AddSlot().AutoHeight()
        [
            SNew(SBorder).BorderImage(FAppStyle::GetBrush("ToolPanel.GroupBorder")).Padding(FMargin(10, 8))
            [
                SNew(SVerticalBox)
                + SVerticalBox::Slot().AutoHeight()[Label(LOCTEXT("Target", "导入位置"), TEXT("SmallText.Subdued"))]
                + SVerticalBox::Slot().AutoHeight().Padding(0, 2, 0, 7)[Label(Text(View, TEXT("target")))]
                + SVerticalBox::Slot().AutoHeight()[Buttons]
            ]
        ];
    }

    const FString Feedback = bImporting ? LOCTEXT("Importing", "正在把本批资产写入工程…").ToString()
        : (!BridgeMessage.IsEmpty() ? BridgeMessage : Text(View, TEXT("message")));
    if (!Feedback.IsEmpty())
    {
        Page->AddSlot().AutoHeight().Padding(0, 8, 0, 0)[Label(Feedback, TEXT("SmallText.Subdued"))];
    }
    if (bHasReceipt)
    {
        Page->AddSlot().AutoHeight().Padding(0, 10, 0, 0)
        [
            SNew(SWrapBox).UseAllottedSize(true).InnerSlotPadding(FVector2D(8, 5))
            + SWrapBox::Slot()
            [
                SNew(SButton).Tag(TEXT("DiskImport.OpenReview"))
                .ButtonStyle(FAppStyle::Get(), "PrimaryButton")
                .Text(LOCTEXT("Review", "前往入库批审"))
                .OnClicked(this, &SAssetForgeDiskImport::OpenReview)
            ]
            + SWrapBox::Slot()
            [
                SNew(SButton).Tag(TEXT("DiskImport.NewBatch"))
                .Text(LOCTEXT("NewBatch", "导入下一批"))
                .OnClicked_Lambda([this]()
                {
                    bExpanded = false;
                    Run(TEXT("reset"));
                    return FReply::Handled();
                })
            ]
        ];
    }

    Content->SetContent(Page);
}

#undef LOCTEXT_NAMESPACE
