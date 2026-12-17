"""明确列出允许批量读取的原生 API，拒绝依靠 Get 前缀推断副作用。"""

PROFILE_MEMBERS = {
    "model": {
        "ISldWorks": ("RevisionNumber GetProcessID GetMathUtility"),
        "IModelDoc2": (
            "GetTitle GetType GetPathName GetSaveFlag GetUnits GetConfigurationNames "
            "GetConfigurationCount GetConfigurationByName GetActiveConfiguration "
            "GetModelViewNames GetModelViewCount GetFeatureCount GetEquationMgr "
            "GetActiveSketch2 GetCurrentCoordinateSystemName GetFirstModelView "
            "GetLayerManager IsOpenedReadOnly IsOpenedViewOnly IsActive IsEditingSelf "
            "get:Visible get:Extension get:SelectionManager get:ConfigurationManager "
            "get:FeatureManager get:SketchManager get:ActiveView get:LengthUnit "
            "FirstFeature Parameter"
        ),
        "IModelDocExtension": (
            "CreateMassProperty CreateMassProperty2 GetLastFeatureAdded "
            "GetCoordinateSystemTransformByName GetWhatsWrongCount GetVisibleBox "
            "GetModelViewCount GetModelViews Get3DViewCount Get3DViewNames "
            "GetAnnotationCount GetAttachmentCount GetCameraCount GetDecalsCount "
            "IsFutureVersion IsConverted GetDraftingStandardNames get:CustomPropertyManager "
            "GetAnnotations"
        ),
        "IConfigurationManager": ("get:ActiveConfiguration GetConfigurationParamsCount"),
        "IConfiguration": (
            "get:Name get:Description get:CustomPropertyManager get:Type IsSpeedPak "
            "IsDerived IsLoaded IsDirty GetChildrenCount GetChildren GetDisplayStates "
            "GetDisplayStatesCount GetParent GetParameterCount GetCustomPropertiesCount"
        ),
        "ICustomPropertyManager": ("GetNames get:Count GetType2"),
        "IFeatureManager": ("GetFeatureCount GetFeatures IsNameUsed"),
        "IFeature": (
            "get:Name GetID GetTypeName2 GetNextFeature GetFirstSubFeature "
            "GetNextSubFeature GetSpecificFeature2 GetDefinition GetChildren GetParents "
            "GetOwnerFeature IsSuppressed2 IsRolledBack IsFrozen IsHiddenLock IsBase2 "
            "GetUpdateStamp GetBox GetFaceCount GetFaces GetFirstDisplayDimension "
            "GetNextDisplayDimension GetAffectedFaces GetAffectedFaceCount GetEditStatus "
            "GetErrorCode2 GetCreatedVersion GetModifiedVersion Parameter "
            "get:CustomPropertyManager"
        ),
        "IEquationMgr": (
            "GetCount get:Value get:Equation get:GlobalVariable get:Disabled "
            "GetDisabledEquationCount get:LinkToFile get:FilePath get:AutomaticSolveOrder "
            "get:AutomaticRebuild GetConfigurationOption"
        ),
        "ISelectionMgr": (
            "GetSelectedObjectCount2 GetSelectedObject6 GetSelectedObjectType3 "
            "GetSelectedObjectsComponent4 GetSelectedObjectsDrawingView2 GetSelectionPoint2 "
            "GetSelectionPointInSketchSpace2"
        ),
        "IModelView": (
            "get:Scale2 get:Orientation3 get:Translation3 get:Transform get:DisplayMode "
            "GetVisibleBox GetNext HasPerspective get:FrameWidth get:FrameHeight"
        ),
        "IDimension": (
            "get:Name get:SystemValue get:FullName get:DrivenState GetType GetFeatureOwner "
            "GetSystemValue3 GetReferencePointsCount GetNameForSelection GetToleranceType "
            "IsReference IsAppliedToAllConfigurations IsDesignTableDimension"
        ),
        "IDisplayDimension": (
            "GetNameForSelection GetDimension2 GetAnnotation GetText get:Type2 "
            "IsReferenceDim IsHoleCallout get:IsLinked GetLinkedText GetPrimaryPrecision2 "
            "GetAlternatePrecision2 GetOverride GetOverrideValue GetNext5"
        ),
    },
    "solid": {
        "IPartDoc": (
            "GetBodies2 GetPartBox GetMaterialPropertyName2 GetNamedEntitiesCount "
            "GetNamedEntities GetEntityByName GetEntityName FeatureByName IsWeldment "
            "IsMirrored GetExplodedViewCount GetExplodedViewNames"
        ),
        "IBody2": (
            "get:Name get:Visible GetBodyBox GetFaces GetEdges GetFaceCount GetEdgeCount "
            "GetVertexCount GetVertices GetMassProperties GetType GetFeatures "
            "GetFeatureCount GetExtremePoint IsSheetMetal IsTemporaryBody IsMeshBody "
            "IsGraphicsBody IsPatternSeed GetMaterialPropertyName"
        ),
        "IFace2": (
            "GetArea GetSurface GetBox GetEdges GetEdgeCount GetBody GetLoops GetLoopCount "
            "GetFirstLoop GetNextFace GetFeature GetUVBounds GetClosestPointOn "
            "FaceInSurfaceSense get:Normal"
        ),
        "IEdge": (
            "GetStartVertex GetEndVertex GetCurve GetCurveParams3 GetBody GetID "
            "GetTangentEdges GetTangentEdgesCount GetCoEdges GetTwoAdjacentFaces2 "
            "GetClosestPointOn"
        ),
        "IVertex": ("GetPoint GetEdges GetAdjacentFaces GetClosestPointOn"),
        "ICoEdge": ("GetEdge GetLoop GetPartner GetSense GetNext GetCurve"),
        "ILoop2": (
            "GetEdges GetEdgeCount GetCoEdges GetCoEdgeCount GetFirstCoEdge GetNext "
            "GetVertices GetVertexCount GetFace IsOuter"
        ),
        "ISurface": (
            "IsPlane IsCylinder IsCone IsSphere IsTorus IsOffset IsParametric "
            "get:CylinderParams get:PlaneParams get:ConeParams2 get:TorusParams "
            "get:SphereParams GetClosestPointOn GetProfileCurve GetProjectedPointOn"
        ),
        "ICurve": (
            "Identity IsCircle IsLine IsBcurve IsEllipse IsTrimmedCurve GetEllipseParams "
            "get:LineParams get:CircleParams GetClosestPointOn GetLength3 GetEndParams "
            "GetBaseCurve Evaluate2"
        ),
        "IMassProperty": (
            "get:Mass get:Volume get:SurfaceArea get:CenterOfMass get:Density "
            "get:UseSystemUnits get:PrincipleAxesOfInertia get:PrincipleMomentsOfInertia "
            "get:OverrideMass get:OverrideCenterOfMass GetMomentOfInertia"
        ),
        "IMassProperty2": (
            "get:Mass get:Volume get:SurfaceArea get:CenterOfMass get:Density GetMomentOfInertia"
        ),
        "IMathUtility": ("CreatePoint CreateVector CreateTransform ComposeTransform"),
        "IMathPoint": (
            "get:ArrayData MultiplyTransform AddVector SubtractVector Subtract Scale ConvertToVector"
        ),
        "IMathVector": (
            "get:ArrayData MultiplyTransform Add Subtract Scale GetLength Dot Cross ConvertToPoint Normalise"
        ),
        "IMathTransform": ("get:ArrayData Inverse Multiply"),
    },
    "sketch": {
        "ISketchManager": ("get:ActiveSketch GetSketchBlockDefinitions GetSketchBlockDefinitionCount"),
        "ISketch": (
            "GetSketchSegments GetSketchPoints2 GetSketchBlockInstances "
            "GetConstrainedStatus Is3D get:ModelToSketchTransform get:RelationManager "
            "GetSketchPointsCount2 GetSketchBlockInstanceCount GetSketchPaths "
            "GetSketchPathCount GetSketchPictureCount GetSketchPictures "
            "GetSketchRegionCount GetSketchRegions GetSketchContourCount GetSketchContours "
            "GetSketchSlotCount GetSketchSlots GetSketchTextSegments GetContourEdgeCount "
            "GetContourEdges GetReferenceEntity GetAutomaticSolve GetLineCount2 GetArcCount "
            "GetEllipseCount GetParabolaCount"
        ),
        "ISketchSegment": (
            "GetType GetID GetLength GetName get:ConstructionGeometry get:Layer GetSketch "
            "GetRelations GetRelationsCount GetSketchPaths GetSketchPathCount GetSketchSlot "
            "IsBendLine"
        ),
        "ISketchPoint": (
            "get:X get:Y get:Z GetID get:Type get:Layer GetSketch GetRelations "
            "GetRelationsCount GetSketchSlot"
        ),
        "ISketchArc": (
            "GetStartPoint2 GetEndPoint2 GetCenterPoint2 GetRadius IsCircle GetRotationDir GetNormalVector"
        ),
        "ISketchLine": ("GetStartPoint2 GetEndPoint2 get:Angle GetBendLineDirection"),
        "ISketchContour": ("GetEdgesCount GetSketchSegmentsCount GetSketchSegments IsClosed"),
        "ISketchRegion": ("GetEdgesCount"),
        "ISketchSlot": ("get:LengthType get:Length GetCenterPoint GetSlotPoints"),
        "ISketchRelationManager": ("GetRelations GetRelationsCount GetAllowedRelations"),
        "ISketchRelation": (
            "GetEntities GetEntitiesCount GetRelationType GetEntitiesType "
            "GetDefinitionEntities2 GetDisplayDimension"
        ),
        "ISketchBlockInstance": (
            "get:Definition get:InstancePosition get:Angle get:Scale2 get:Name GetSketch "
            "get:BlockToSketchTransform get:Layer GetAttributeCount GetAttributes "
            "GetAttributeValue get:LockAngle get:Visible GetScale3"
        ),
        "ISketchBlockDefinition": (
            "GetFeature GetInstances GetInstanceCount GetSketch get:LinkToFile get:FileName "
            "GetLineCount GetArcCount GetEllipseCount GetNoteCount GetNotes "
            "GetDisplayDimensionCount GetDisplayDimensions"
        ),
    },
    "sheet_metal": {
        "ISheetMetalFeatureData": (
            "get:BendRadius get:Thickness get:UseAutoRelief get:AutoReliefType "
            "get:ReliefRatio get:UseMaterialSheetMetalParameters GetCustomBendAllowance "
            "GetUseGaugeTable GetOverrideDefaultParameter2"
        ),
        "ICustomBendAllowance": (
            "get:Type get:BendTableFile get:KFactor get:BendAllowance get:BendDeduction"
        ),
        "IBaseFlangeFeatureData": (
            "get:Thickness get:BendRadius get:ReverseDirection get:ReverseThickness "
            "get:UseGaugeTable get:GaugeTablePath get:ThicknessTableName get:TableThickness "
            "get:OverrideThickness get:TableRadius get:OverrideRadius get:KFactor "
            "get:OverrideKFactor get:TableKFactor get:UseMaterialSheetMetalParameters "
            "get:UseDefaultBendAllowance GetCustomBendAllowance "
            "get:OverrideDefaultSheetMetalParameters get:UseDefaultBendRelief "
            "get:ReliefType get:UseReliefRatio get:ReliefRatio get:ReliefWidth "
            "get:ReliefDepth get:D1EndConditionType get:D1EndConditionDistance "
            "get:D2EndConditionType get:D2EndConditionDistance get:SymmetricThickness"
        ),
        "IEdgeFlangeFeatureData": (
            "get:UseDefaultBendRadius get:BendRadius get:BendAngle get:OffsetType "
            "get:ReverseOffset get:OffsetDistance get:PositionType get:AutoReliefType "
            "get:ReliefWidth get:ReliefDepth GetCustomBendAllowance "
            "get:UseDefaultBendAllowance get:UseDefaultBendRelief GetEdgeCount "
            "get:GapDistance get:LockAngle"
        ),
        "ISketchedBendFeatureData": (
            "get:PositionType get:ReverseDirection get:BendAngle get:UseDefaultBendRadius "
            "get:BendRadius GetCustomBendAllowance get:UseDefaultBendAllowance "
            "get:UseGaugeTable"
        ),
        "IFlatPatternFeatureData": (
            "get:MergeFace get:CornerTreatment get:CornerTrimReliefType "
            "get:CornerTrimReliefDistance get:BreakCornerType get:BreakCornerRadius "
            "get:SimplifyBends get:ShowSlitInCornerRelief"
        ),
    },
    "assembly": {
        "IAssemblyDoc": (
            "GetComponentCount GetComponents GetComponentByName GetBox FeatureByName "
            "GetLightWeightComponentCount GetExplodedViewCount GetExplodedViewNames2 "
            "IsRouteAssembly GetLargeDesignReviewState IsComponentTreeValid "
            "GetUnloadedComponentNames"
        ),
        "IComponent2": (
            "get:Name2 GetPathName GetBox GetChildren GetSuppression2 get:Transform2 "
            "IsFixed get:Visible get:ReferencedConfiguration get:ReferencedDisplayState2 "
            "get:IsVirtual get:IsSpeedPak get:IsGraphicsOnly GetConfigurationCount "
            "GetConfigurationNames IsLoaded IsSuppressed IsHidden IsMirrored "
            "IsPatternInstance IsEnvelope IsRoot GetMates GetBody GetBodies2 GetParent "
            "GetType GetTotalTransform GetSelectByIDString"
        ),
        "IMate2": (
            "GetMateEntityCount MateEntity get:Type get:Alignment get:CanBeFlipped "
            "get:MaximumVariation get:MinimumVariation get:Flipped get:DisplayDimension2 "
            "get:DistanceFirstArcCondition get:DistanceSecondArcCondition "
            "GetConcentricAlignmentType GetMaximumMisalignedDeviation"
        ),
        "IMateEntity2": (
            "GetEntityParamsSize get:EntityParams get:Reference get:ReferenceType2 get:ReferenceComponent"
        ),
    },
    "drawing": {
        "IDrawingDoc": (
            "FeatureByName GetSheetNames GetCurrentSheet GetFirstView GetViews "
            "GetSheetCount GetViewCount GetBlockDefinitionCount GetBlockDefinitions "
            "get:ActiveDrawingView IsDetailingMode GetEditSheet get:Sheet"
        ),
        "ISheet": (
            "GetName GetID GetProperties2 GetViews GetSize GetTemplateName "
            "GetSheetFormatName get:CustomPropertyView GetBomTable GetMagneticLinesCount "
            "IsLoaded"
        ),
        "IView": (
            "GetName2 GetOutline GetNextView get:ScaleDecimal get:Position "
            "get:UseSheetScale get:ScaleRatio get:PositionLocked "
            "get:ReferencedConfiguration GetReferencedModelName GetOrientationName "
            "GetTableAnnotations GetTableAnnotationCount GetDisplayDimensionCount "
            "GetDisplayDimensions IsFlatPatternView GetBendLines GetBendLineCount "
            "GetBodiesCount GetUniqueName GetNotes GetNoteCount GetRevisionCloudCount "
            "GetVisibleComponents GetVisibleComponentCount GetDependentViews "
            "GetDependentViewCount GetBaseView IsCropped IsBroken IsExploded IsModelLoaded "
            "IsModelOutOfDate GetAnnotationCount GetAnnotations GetDisplayMode2 GetVisible "
            "GetSectionLines GetSection GetFirstDisplayDimension5 GetFirstTableAnnotation "
            "get:Sheet"
        ),
        "ITableAnnotation": (
            "GetNext GetAnnotation get:Type get:ColumnCount get:RowCount get:TotalRowCount "
            "get:TotalColumnCount GetHeaderCount GetHeaderStyle GetColumnWidth GetRowHeight "
            "get:RowHidden get:ColumnHidden get:Text2 get:DisplayedText2 GetColumnTitle2 "
            "GetColumnType3 GetCellEquation"
        ),
        "IAnnotation": (
            "GetType GetSpecificAnnotation GetPosition GetName GetNext3 GetLeaderCount "
            "GetLeaderStyle IsDangling IsDimXpert GetAttachedEntityCount3 "
            "GetAttachedEntities3"
        ),
        "INote": (
            "GetText GetName GetTextCount GetTextAtIndex GetHeight GetHeightInPoints "
            "GetAnnotation GetLeaderCount GetBalloonStyle IsBomBalloon IsCompoundNote "
            "IsAttached get:IsBendLineNote get:LockPosition"
        ),
    },
}


def expand(interfaces):
    """把按接口组织的紧凑清单转换成完整 dispatch 键集合。"""
    return frozenset(
        f"sldworks.{iface}.{token if ':' in token else 'method:' + token}"
        for iface, members in interfaces.items()
        for token in members.split()
    )


PROFILES = {name: expand(group) for name, group in PROFILE_MEMBERS.items()}
READ_KEYS = frozenset().union(*PROFILES.values())

# 这些原生接口可改变 CAD 状态，仅走带写权限的 invoke/batch。
EDIT_KEYS = expand(
    {
        "IModelDoc2": ("ShowNamedView2 ViewZoomToSelection ViewZoomTo2 InsertAxis2 InsertRib2 InsertNote"),
        "IModelDocExtension": ("SelectByID2 SelectByRay MultiSelect2"),
        "IFeatureManager": (
            "FeatureCircularPattern5 FeatureRevolveCut2 FeatureCutThin2 "
            "FeatureExtrusionThin2 InsertProtrusionBlend2 InsertProtrusionSwept4 "
            "InsertSheetMetalGussetFeature3 InsertSheetMetalLoftedBend2 "
            "InsertSheetMetalCornerTrim InsertSheetMetalMiterFlange InsertSheetMetal3dBend "
            "InsertConvertToSheetMetal2 InsertWeldmentFeature InsertWeldmentCutList2 "
            "InsertWeldmentTrimFeature2 InsertDerivedPattern2 InsertRib"
        ),
        "ISketchManager": (
            "CreatePoint CreateLine CreateCenterLine CreateCircle CreateCircleByRadius "
            "CreateArc Create3PointArc CreateTangentArc CreateEllipse CreateEllipticalArc "
            "CreateSpline2 CreateCornerRectangle CreateCenterRectangle "
            "Create3PointCornerRectangle Create3PointCenterRectangle CreatePolygon "
            "CreateSketchSlot CreateLinearSketchStepAndRepeat "
            "CreateCircularSketchStepAndRepeat InsertSketchBlockInstance"
        ),
        "ISketchSegment": ("Select2 set:ConstructionGeometry"),
        "ISketchPoint": ("Select2 SetCoords"),
        "ISketchArc": ("SetRadius"),
        "ISketchBlockInstance": ("set:InstancePosition set:Angle set:Scale2"),
        "IAssemblyDoc": ("CreateMateData CreateMate AddMate5"),
        "ICoincidentMateFeatureData": ("set:EntitiesToMate set:MateAlignment"),
        "IConcentricMateFeatureData": ("set:EntitiesToMate set:MateAlignment set:LockRotation"),
        "IDistanceMateFeatureData": ("set:EntitiesToMate set:Distance set:FlipDimension set:MateAlignment"),
        "IDrawingDoc": (
            "ActivateView ActivateSheet CreateUnfoldedViewAt3 CreateSectionViewAt5 "
            "CreateDetailViewAt4 CreateAuxiliaryViewAt2"
        ),
        "IView": ("set:ScaleDecimal set:UseSheetScale set:Position SetVisible"),
        "ISheet": ("SetScale"),
        "IAnnotation": ("SetPosition2"),
    }
)
