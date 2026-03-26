# Format XML PLCopen compatible EME — Guide technique

Ce document décrit la structure exacte du fichier XML que `st2plcopen` génère pour être
compatible avec **EcoStruxure Machine Expert** (EME / CODESYS). Il s'adresse aux
développeurs qui souhaitent comprendre, étendre ou reproduire ce format.

---

## Table des matières

1. [Vue d'ensemble du format](#1-vue-densemble-du-format)
2. [Squelette du fichier XML](#2-squelette-du-fichier-xml)
3. [Section `<resource>` — GVL et addData](#3-section-resource--gvl-et-adddata)
   - [GVL — globalVars](#31-gvl--globalvars)
   - [Interfaces](#32-interfaces)
   - [Types (enum / struct)](#33-types-enum--struct)
   - [POUs (FUNCTION_BLOCK, PROGRAM)](#34-pous-function_block-program)
   - [ObjectId du resource](#35-objectid-du-resource)
4. [Section `<configuration>` — Hardware addData](#4-section-configuration--hardware-adddata)
5. [Section `<addData>` racine — ProjectStructure](#5-section-adddata-racine--projectstructure)
6. [ObjectIds — règles de génération](#6-objectids--règles-de-génération)
7. [Pourquoi le format resource/addData et pas types/pous](#7-pourquoi-le-format-resourceadddata-et-pas-typespous)
8. [Causes d'échec à l'import et corrections](#8-causes-déchec-à-limport-et-corrections)

---

## 1. Vue d'ensemble du format

EME utilise une variante du standard **PLCopen TC6.0200** enrichie d'extensions
propriétaires **3S/CODESYS** encapsulées dans des éléments `<data name="...">` avec
un namespace dédié :

```
http://www.3s-software.com/plcopenxml
```

Le format retenu par `st2plcopen` est le format **natif EME** dit `resource/addData` :
les types, interfaces et POUs ne sont **pas** placés dans les sections standard
`<types><pous>` mais sont embarqués comme blobs XML dans les éléments `<addData>`
à l'intérieur du `<resource>`. Ce choix est le seul qui permette à EME de :

- Reconnaître la configuration cible (hardware Device tree)
- Créer la structure de dossiers dans l'arbre IDE (`ProjectStructure`)
- Accepter les constructions OOP (EXTENDS, IMPLEMENTS, methods)

---

## 2. Squelette du fichier XML

```xml
<?xml version="1.0" encoding="utf-8"?>
<project xmlns="http://www.plcopen.org/xml/tc6_0200"
         xmlns:xhtml="http://www.w3.org/1999/xhtml">
  <fileHeader companyName="..." productName="..." productVersion="..."
              creationDateTime="..." />
  <contentHeader name="NomProjet" modificationDateTime="...">
    <coordinateInfo>
      <fbd><scaling x="1" y="1" /></fbd>
      <ld><scaling x="1" y="1" /></ld>
      <sfc><scaling x="1" y="1" /></sfc>
    </coordinateInfo>
  </contentHeader>

  <!-- ① Types et POUs standard PLCopen — VIDES en mode natif EME -->
  <types>
    <dataTypes />
    <pous />
  </types>

  <!-- ② Instances — contient la configuration PLC et tout le code applicatif -->
  <instances>
    <configurations>
      <configuration name="TLCC">          <!-- nom de la config EME, ex: TLCC pour M258 -->

        <resource name="Application">
          <!-- ③ GVL(s) — globalVars directement dans le resource -->
          <!-- ④ Types, interfaces, POUs — dans addData -->
          <addData>
            ...
          </addData>
        </resource>

        <!-- ⑤ Hardware Device tree — addData au niveau configuration -->
        <addData>
          ...
        </addData>

      </configuration>
    </configurations>
  </instances>

  <!-- ⑥ ProjectStructure — arbre de dossiers IDE -->
  <addData>
    <data name="http://www.3s-software.com/plcopenxml/projectstructure"
          handleUnknown="implementation">
      <ProjectStructure>
        ...
      </ProjectStructure>
    </data>
  </addData>

</project>
```

---

## 3. Section `<resource>` — GVL et addData

### 3.1 GVL — globalVars

Les GVL sont placés **directement dans `<resource>`**, avant `<addData>` (indentation 10 espaces).

```xml
<resource name="Application">

  <globalVars name="GVL" constant="true">
    <variable name="G_TCP_PORT">
      <type><UINT /></type>
      <initialValue><simpleValue value="5355" /></initialValue>
    </variable>
    <variable name="G_TIMEOUT_MS">
      <type><DINT /></type>
      <initialValue><simpleValue value="5000" /></initialValue>
    </variable>
    <addData>
      <!-- qualified_only si {attribute 'qualified_only'} présent -->
      <data name="http://www.3s-software.com/plcopenxml/attributes"
            handleUnknown="implementation">
        <Attributes>
          <Attribute Name="qualified_only" Value="" />
        </Attributes>
      </data>
      <data name="http://www.3s-software.com/plcopenxml/objectid"
            handleUnknown="discard">
        <ObjectId>uuid-stable-du-gvl</ObjectId>
      </data>
    </addData>
  </globalVars>

  <!-- Plusieurs GVL possibles (GVL, GVL_Config, ...) -->
  <globalVars name="GVL_Config">
    ...
  </globalVars>

  <addData>
    ...
  </addData>

</resource>
```

**Points clés :**
- `constant="true"` si `VAR_GLOBAL CONSTANT`, absent sinon.
- L'attribut `qualified_only` est dans un `<data name=".../attributes">` **dans** le `<addData>` du globalVars.
- Chaque GVL a son propre `ObjectId` stable (UUID v5 déterministe basé sur le nom).

### 3.2 Interfaces

Les interfaces sont encapsulées dans `<data name=".../interface">` dans le `<addData>` du resource.

```xml
<addData>
  <data name="http://www.3s-software.com/plcopenxml/interface"
        handleUnknown="implementation">
    <Interface name="I_Axis" ObjectId="uuid-de-I_Axis">
      <Methods>

        <Method name="Configure" ObjectId="uuid-de-I_Axis.Configure">
          <interface>
            <returnType><BOOL /></returnType>
            <inputVars>
              <variable name="diNormNumerator"><type><DINT /></type></variable>
              <variable name="bInvertDirection"><type><BOOL /></type></variable>
            </inputVars>
          </interface>
          <addData />
        </Method>

        <Method name="MoveAbsolute" ObjectId="uuid-de-I_Axis.MoveAbsolute">
          <interface>
            <!-- pas de returnType si méthode sans retour -->
            <inputVars>
              <variable name="bExecute"><type><BOOL /></type></variable>
              <variable name="diTarget"><type><DINT /></type></variable>
            </inputVars>
          </interface>
          <addData />
        </Method>

      </Methods>
    </Interface>
  </data>
</addData>
```

**Points clés :**
- Une balise `<data name=".../interface">` par interface.
- `<returnType>` absent si la méthode ne retourne rien (procédure).
- `<addData />` vide obligatoire après chaque `<Method>`.
- Toutes les méthodes doivent être listées — EME utilise cette liste pour valider
  les `IMPLEMENTS` dans les FUNCTION_BLOCK.

### 3.3 Types (enum / struct)

Les types sont encapsulés dans `<data name=".../datatype">` dans le `<addData>` du resource.

**Enum :**
```xml
<data name="http://www.3s-software.com/plcopenxml/datatype"
      handleUnknown="implementation">
  <dataType name="E_AxisState">
    <baseType>
      <enum>
        <values>
          <value name="AX_DISABLED">
            <initialValue><simpleValue value="0" /></initialValue>
          </value>
          <value name="AX_POWER_ON">
            <initialValue><simpleValue value="1" /></initialValue>
          </value>
        </values>
      </enum>
    </baseType>
    <addData>
      <data name="http://www.3s-software.com/plcopenxml/objectid"
            handleUnknown="discard">
        <ObjectId>uuid-de-E_AxisState</ObjectId>
      </data>
    </addData>
  </dataType>
</data>
```

**Struct :**
```xml
<data name="http://www.3s-software.com/plcopenxml/datatype"
      handleUnknown="implementation">
  <dataType name="ST_Command">
    <baseType>
      <struct>
        <variable name="eType"><type><derived name="E_CommandType" /></type></variable>
        <variable name="diValue"><type><DINT /></type></variable>
      </struct>
    </baseType>
    <addData>
      <data name="http://www.3s-software.com/plcopenxml/objectid"
            handleUnknown="discard">
        <ObjectId>uuid-de-ST_Command</ObjectId>
      </data>
    </addData>
  </dataType>
</data>
```

### 3.4 POUs (FUNCTION_BLOCK, PROGRAM)

Les POUs sont encapsulés dans `<data name=".../pou">` dans le `<addData>` du resource.

```xml
<data name="http://www.3s-software.com/plcopenxml/pou"
      handleUnknown="implementation">
  <pou name="FB_Apple2" pouType="functionBlock">

    <!-- Héritage et implémentation d'interfaces -->
    <addData>
      <data name="http://www.3s-software.com/plcopenxml/pouinheritance"
            handleUnknown="implementation">
        <Inheritance>
          <Extends>FB_InsertionDevice</Extends>
          <Implements>I_Axis</Implements>         <!-- une balise par interface -->
        </Inheritance>
      </data>
    </addData>

    <!-- Variables de la déclaration principale du FB -->
    <interface>
      <localVars>
        <variable name="_maVar"><type><DINT /></type></variable>
      </localVars>
    </interface>

    <!-- Corps principal (code du FB hors méthodes) -->
    <body>
      <ST>
        <xhtml xmlns="http://www.w3.org/1999/xhtml">// code ST ici</xhtml>
      </ST>
    </body>

    <!-- Méthodes -->
    <addData>
      <data name="http://www.3s-software.com/plcopenxml/method"
            handleUnknown="implementation">
        <Method name="Configure" ObjectId="uuid-de-FB_Apple2.Configure">
          <interface>
            <returnType><BOOL /></returnType>
            <inputVars>
              <variable name="diParam"><type><DINT /></type></variable>
            </inputVars>
            <localVars>
              <variable name="_local"><type><BOOL /></type></variable>
            </localVars>
          </interface>
          <body>
            <ST>
              <xhtml xmlns="http://www.w3.org/1999/xhtml">
// Corps de la méthode Configure en texte ST brut
_maVar := diParam;
Configure := TRUE;
              </xhtml>
            </ST>
          </body>
          <addData>
            <data name="http://www.3s-software.com/plcopenxml/objectid"
                  handleUnknown="discard">
              <ObjectId>uuid-de-FB_Apple2.Configure</ObjectId>
            </data>
          </addData>
        </Method>
      </data>

      <!-- ObjectId du POU lui-même -->
      <data name="http://www.3s-software.com/plcopenxml/objectid"
            handleUnknown="discard">
        <ObjectId>uuid-de-FB_Apple2</ObjectId>
      </data>
    </addData>

  </pou>
</data>
```

**Points clés :**
- `pouType` : `"functionBlock"` ou `"program"`.
- `<Extends>` et `<Implements>` dans un `<data name=".../pouinheritance">`.
- Le code ST est en texte **non-échappé** dans `<xhtml>` (les `<`, `>`, `&` doivent être échappés : `&lt;`, `&gt;`, `&amp;`).
- Les `<localVars>` d'une méthode sont les variables `VAR … END_VAR` locales à la méthode.
- L'`ObjectId` du POU est dans un `<data name=".../objectid">` **dans l'addData du POU**, pas dans l'interface.
- Chaque méthode a son propre `ObjectId` stable.

### 3.5 ObjectId du resource

Le dernier élément du `<addData>` du resource est l'`ObjectId` du resource lui-même :

```xml
<addData>
  <!-- ... types, interfaces, POUs ... -->
  <data name="http://www.3s-software.com/plcopenxml/objectid"
        handleUnknown="discard">
    <ObjectId>uuid-stable-du-resource-Application</ObjectId>
  </data>
</addData>
```

---

## 4. Section `<configuration>` — Hardware addData

Pour qu'EME reconnaisse la configuration cible et accepte l'import, le bloc `<addData>`
au niveau `<configuration>` doit contenir l'arbre complet du hardware Device du projet.

Ce bloc ne peut **pas être reconstitué manuellement** — il doit être **extrait d'un export EME**
du projet cible via **File → Export PLCopen XML**.

```xml
<configuration name="TLCC">
  <resource name="Application">
    ...
  </resource>

  <!-- OBLIGATOIRE pour l'import avec reconnaissance de cible -->
  <addData>
    <data name="http://www.3s-software.com/plcopenxml/devicedescription"
          handleUnknown="implementation">
      <Device ...>
        <!-- Arbre complet : M258, modules I/O, bus CANopen, nœuds TLC6, etc. -->
        ...
      </Device>
    </data>
    <!-- ObjectId de la configuration elle-même -->
    <data name="http://www.3s-software.com/plcopenxml/objectid"
          handleUnknown="discard">
      <ObjectId>55c7a41b-ed0d-46ca-9e19-65b2ae638bb5</ObjectId>  <!-- UUID réel de la config -->
    </data>
  </addData>

</configuration>
```

**Point critique :** l'`ObjectId` de la `<configuration>` dans ce bloc `<addData>` doit être
l'UUID **réel** attribué par EME lors de la création du projet — pas un UUID généré
arbitrairement. C'est cet UUID qui est référencé dans la `ProjectStructure` (section 5)
pour établir la correspondance entre l'import et la cible physique.

---

## 5. Section `<addData>` racine — ProjectStructure

La `ProjectStructure` décrit l'arborescence des dossiers visible dans l'IDE EME.
Elle est placée dans le `<addData>` **à la racine du projet** (frère de `<instances>`).

```xml
<addData>
  <data name="http://www.3s-software.com/plcopenxml/projectstructure"
        handleUnknown="implementation">
    <ProjectStructure>

      <!-- Nœud configuration — ObjectId DOIT correspondre à celui du hardware addData -->
      <Object Name="TLCC" ObjectId="55c7a41b-ed0d-46ca-9e19-65b2ae638bb5">

        <!-- Nœud Application (resource) -->
        <Object Name="Application" ObjectId="uuid-stable-Application">

          <!-- GVLs à la racine de l'Application -->
          <Object Name="GVL" ObjectId="uuid-stable-GVL" />
          <Object Name="GVL_Config" ObjectId="uuid-stable-GVL_Config" />

          <!-- Dossier HAL -->
          <Folder Name="HAL">
            <Object Name="FB_Axis_Virtual"
                    ObjectId="uuid-stable-FB_Axis_Virtual">
              <!-- Méthodes du FB -->
              <Object Name="Configure"
                      ObjectId="uuid-stable-FB_Axis_Virtual.Configure" />
              <Object Name="Execute"
                      ObjectId="uuid-stable-FB_Axis_Virtual.Execute" />
            </Object>
          </Folder>

          <!-- Dossier Interfaces -->
          <Folder Name="Interfaces">
            <Object Name="I_Axis" ObjectId="uuid-stable-I_Axis">
              <Object Name="Configure" ObjectId="uuid-stable-I_Axis.Configure" />
              <Object Name="MoveAbsolute" ObjectId="uuid-stable-I_Axis.MoveAbsolute" />
              <!-- toutes les méthodes -->
            </Object>
          </Folder>

          <!-- Dossier Types -->
          <Folder Name="Types">
            <Object Name="E_AxisState" ObjectId="uuid-stable-E_AxisState" />
            <Object Name="ST_Command" ObjectId="uuid-stable-ST_Command" />
          </Folder>

          <!-- PLC_PRG à la racine -->
          <Object Name="PLC_PRG" ObjectId="uuid-stable-PLC_PRG" />

        </Object>
      </Object>

    </ProjectStructure>
  </data>
</addData>
```

**Points clés :**
- L'`ObjectId` du nœud `TLCC` (ou autre nom de config) doit être **identique** à celui
  du `<addData>` hardware de la `<configuration>` (section 4).
- Les `ObjectId` des POUs, méthodes, types et interfaces doivent être **stables** (mêmes
  valeurs à chaque génération) pour éviter des duplications à l'import répété.
- Les types (enum/struct) apparaissent sans sous-enfants (pas de méthodes).
- Les interfaces apparaissent avec leurs méthodes comme enfants.
- Les GVL apparaissent sans sous-enfants.

---

## 6. ObjectIds — règles de génération

Les `ObjectId` sont des **UUID v5** générés de façon déterministe à partir d'un namespace
fixe et d'un nom qualifié. Cela garantit que le même nom produit toujours le même UUID,
évitant ainsi des duplications lors des imports répétés.

```python
import uuid

# Namespace fixe arbitraire mais stable — NE PAS CHANGER après la première génération
_UUID_NAMESPACE = uuid.UUID('a1b2c3d4-e5f6-7890-abcd-ef0123456789')

def make_oid(name: str) -> str:
    return str(uuid.uuid5(_UUID_NAMESPACE, name))

# Exemples :
make_oid('GVL')                         # → ObjectId du GVL
make_oid('GVL_Config')                  # → ObjectId de GVL_Config
make_oid('Application')                 # → ObjectId du resource Application
make_oid('FB_Apple2')                   # → ObjectId du FB
make_oid('FB_Apple2.Configure')         # → ObjectId de la méthode Configure
make_oid('I_Axis')                      # → ObjectId de l'interface
make_oid('I_Axis.ResetError')           # → ObjectId de la méthode dans l'interface
make_oid('E_AxisState')                 # → ObjectId du type enum
```

**Exception — configuration hardware :**
L'`ObjectId` de la `<configuration>` (ex: `TLCC`) ne peut **pas** être généré — il est
attribué par EME à la création du projet et doit être extrait du fichier de référence
exporté depuis EME.

---

## 7. Pourquoi le format resource/addData et pas types/pous

PLCopen TC6.0200 définit deux emplacements pour les POUs :

| Format | `<types><pous>` standard | `resource/addData` natif EME |
|---|---|---|
| Compatibilité PLCopen | ✓ Universel | ✗ Spécifique EME/CODESYS |
| Import EME sans erreur | ✓ | ✓ |
| Constructions OOP (EXTENDS, méthodes) | ✗ Ignorées | ✓ Supportées |
| Reconnaissance de la cible hardware | ✗ "No objects" | ✓ |
| Création de dossiers dans l'IDE | ✗ | ✓ |
| ObjectIds stables | ✗ | ✓ |

Le format `<types><pous>` standard importait les objets mais EME leur assignait de nouveaux
ObjectIds aléatoires, rendant impossible la correspondance avec la `ProjectStructure`.
Le format `resource/addData` est le seul à permettre un import complet avec dossiers
et OOP dans EME.

---

## 8. Causes d'échec à l'import et corrections

| Symptôme | Cause | Correction |
|---|---|---|
| "No objects in export file" | `<configuration>` sans hardware addData, ou `--config-name` incorrect | Fournir `--reference` avec un export EME récent ; vérifier le nom de config |
| Objets importés mais dossiers absents | ObjectId du nœud TLCC dans ProjectStructure ≠ ObjectId réel de la config | Extraire le vrai ObjectId depuis le `<addData>` hardware du fichier de référence |
| Méthode absente après import | `END_INTERFACE` manquant → dernière méthode ignorée | Ajouter `END_INTERFACE` à la fin du fichier d'interface |
| GVL manquant après import | Second GVL écrasé par le premier (bug mono-GVL) | Utiliser `gvl_list` au lieu de `gvl_info` dans le générateur |
| OOP ignoré (pas de EXTENDS visible) | POU généré dans `<types><pous>` au lieu de `resource/addData` | Passer en format natif EME (`resource/addData`) |
| Erreur C0032 à la compilation | Appel `INT_TO_TIME` avec un `DINT` | Remplacer par `DINT_TO_TIME` |
| Erreur C0094 à la compilation | Signature de méthode overridée différente de la base | Aligner tous les paramètres (nom, type, valeur par défaut) |
| Erreur C0035/C0004 à la compilation | Méthode à retour BOOL appelée sans affectation sur array d'interfaces | Capturer le retour : `bResult := _apAxis[i].ResetError(...)` |
