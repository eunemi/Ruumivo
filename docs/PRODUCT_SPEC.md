# Ruumivo — Product Specification

## 1. Product Vision
**Ruumivo** is an AI-powered interior design and furniture shopping platform that bridges the gap between visual inspiration and real-world execution. Users upload a photo of their room, explore AI-generated redesigns across curated Indian and international interior styles, discover and customize real shoppable furniture matched to their space, and manage their project budget—all in one cohesive workspace.

## 2. Target Users
- **Homeowners & Renters:** Individuals furnishing a new home or refreshing a room who want to visualize how styles, layouts, and furniture pieces work together before buying.
- **Budget-Conscious Shoppers:** Users who need a cohesive room look within a defined spend limit and want live cost visibility as they swap products.
- **Design Explorers:** Users browsing interior aesthetics for inspiration before committing to a room makeover.

## 3. User Journey (End-to-End)
1. **Discover & Inspire:** User browses the curated inspiration gallery by room type and interior style (Indian or international) and saves favorite looks.
2. **Create Project & Upload Room:** User creates a room project, sets an optional target budget, and securely uploads a photo of their current room.
3. **AI Room Redesign:** User selects a theme/style and optional preferences, triggers an AI redesign, and compares the generated concept against their original room via an interactive before/after view.
4. **Shop & Customize Furniture:** User explores real furniture and decor items matched to the redesign, inspects dimensions/details, and customizes available variants (finish, fabric, color, size).
5. **Manage Budget & Finalize Board:** User adds selected pieces to their room board, monitors total cost vs. target budget, swaps items for budget-friendly alternatives if needed, and clicks through to merchant/partner links to purchase.

## 4. Theme System (Indian & International Interior Styles)
Ruumivo's theme system supports both culturally resonant Indian aesthetics and global interior styles so users can tailor redesigns to local architecture, climate, and furniture availability:

### Indian Interior Styles
- **Indian Contemporary:** Clean modern silhouettes paired with warm teakwood, brass accents, cane/rattan textures, and handloom textiles.
- **Heritage / Chettinad Inspired:** Rich carved solid wood, Athangudi-inspired patterned tiles, antique brass, and earthy terracotta tones.
- **Artisanal Minimal (Jaipur / Craft-Forward):** Limewashed neutral walls, block-printed soft furnishings, natural stone, and understated handcrafted pieces.
- **Tropical Modern (Kerala / Goan):** Airy layouts, sloped-wood warmth, indoor greenery, terrazzo, and breathable cotton/linen upholstery.

### International Interior Styles
- **Japandi:** Warm minimalism blending Japanese craftsmanship and Scandinavian functionality with natural oak and muted neutrals.
- **Scandinavian:** Bright, airy spaces, light woods, cozy textiles, and functional minimalist forms.
- **Mid-Century Modern:** Iconic tapered-leg silhouettes, walnut tones, geometric accents, and warm statement lighting.
- **Minimalist Luxury:** Sculptural furniture, travertine/marble accents, tonal layering, and refined architectural lighting.
- **Industrial Loft:** Exposed brick/concrete textures, blackened steel, distressed leather, and warm Edison-style lighting.

## 5. AI Room Redesign & Furniture Shopping Workflow
1. **Input Conditioning:** User photo is validated, stripped of EXIF metadata, and paired with room type + selected theme from the Theme System.
2. **Concept Generation:** AI pipeline generates redesign variations while respecting room structure (walls, windows, doors, perspective).
3. **Item Detection & Catalog Matching:** Key furniture zones/items in the redesign (e.g., sofa, coffee table, rug, lighting) are matched against real catalog products.
4. **Variant Customization & Budgeting:** Users pick finishes/sizes on matched products and add them to their project board, which recalculates remaining budget in real time.

## 6. Website Scope (MVP — First Target)

### MVP Features (In Scope)
- **Authentication & User Accounts:** Sign up, sign in, session management, and personal project workspace.
- **Project & Room Photo Management:** Create/manage room projects, set target budgets, and upload private room photos securely.
- **AI Room Redesign Studio:** Theme selector (Indian & international styles), async redesign generation with progress state, and accessible before/after comparison.
- **Curated Inspiration Gallery:** Filterable gallery by room type and style with save/bookmark support.
- **Real Furniture Discovery & Customization:** View matched furniture items for a redesign, customize available product variants (color, material, size), and follow outbound merchant links.
- **Room Budget Tracker:** Itemized room board with live spend vs. target budget calculation and item swapping.

### Features Deferred to Future Phases (Out of Scope for MVP)
- **Native Mobile App (React Native + Expo)**
- **AR Furniture Visualization**
- **In-App Checkout & Payment Processing** (MVP uses outbound merchant/partner links)
- **Multi-User Real-Time Collaboration**
- **3D CAD / Architectural Floorplan Exports**

## 7. Mobile Scope (Future Phase)
Once the web MVP is validated, Ruumivo will expand to a **React Native + Expo** mobile app sharing the same backend and data model:
- Mobile-native camera capture for room uploads.
- On-the-go browsing of saved boards, inspirations, and budget tracking.
- **AR Visualization:** Real-scale 3D placement of selected furniture items inside the user's live camera view.
